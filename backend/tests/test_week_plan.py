"""Moteur de planning (F5) : préfiltre code, schéma contraint, matérialisation de la
stratégie restes, retouches API (recalage J+1, libérer/rétablir). LLM factice."""

import datetime as dt

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.db.models import (
    DishType,
    Equipment,
    HouseholdEquipment,
    HouseholdVerdict,
    LeftoverRole,
    MealType,
    PlannedMeal,
    Recipe,
    RecipeEquipment,
    RecipeOrigin,
    RecipeStatus,
    WeekPlan,
)
from app.schemas.week_plan import WEEK_DAYS, week_plan_schema_for
from app.services import week_plan as wp

NEXT_MONDAY = wp.next_monday()


def _recipe(db, title, *, dish_type="main", batch=False, verdict=HouseholdVerdict.to_try,
            status=RecipeStatus.approved, equipment_id=None):
    r = Recipe(
        title=title, dish_type=DishType(dish_type), origin=RecipeOrigin.paper,
        status=status, batch_friendly=batch, household_verdict=verdict,
    )
    db.add(r)
    db.flush()
    if equipment_id:
        db.add(RecipeEquipment(recipe_id=r.id, equipment_id=equipment_id))
    db.commit()
    return r


@pytest.fixture
def clean(db):
    def wipe():
        db.execute(delete(PlannedMeal))
        db.execute(delete(WeekPlan))
        for rid in db.scalars(select(Recipe.id)).all():
            db.delete(db.get(Recipe, rid))
        db.commit()

    wipe()
    yield
    wipe()


@pytest.fixture
def pool(db, clean):
    """8 plats approuvés sans équipement : le pool minimal du moteur."""
    batches = [True, False, True, True, False, True, True, True]
    return [_recipe(db, f"Plat {i}", batch=b) for i, b in enumerate(batches)]


# ── Schéma dynamique ─────────────────────────────────────────────────────────


def _dinners(pool_map, lunch_id):
    out = []
    ids = list(pool_map)
    for i, day in enumerate(WEEK_DAYS):
        rid = ids[i]
        lunch = None if pool_map[rid] or day == "sunday" else lunch_id
        out.append({"day": day, "recipe_id": rid, "dedicated_lunch_recipe_id": lunch,
                    "why": f"parce que {day}"})
    return out


def test_schema_accepts_coherent_week():
    pool_map = {i: (i % 2 == 0) for i in range(1, 8)}  # impairs non batch
    schema = week_plan_schema_for(pool_map, {99})
    schema.model_validate({
        "dinners": _dinners(pool_map, 99),
        "variety_score": 0.8,
        "variety_justification": "variée",
    })


@pytest.mark.parametrize(
    ("mutation", "fragment"),
    [
        # pool_map : ids impairs (indices 0,2,4,6 = lun/mer/ven/dim) NON batch.
        (lambda d: d.pop(), "manquants"),
        (lambda d: d[1].update(recipe_id=d[0]["recipe_id"]), "deux dîners"),
        (lambda d: d[0].update(recipe_id=424242), "hors du pool"),
        (lambda d: d[1].update(dedicated_lunch_recipe_id=99), "batch_friendly"),
        (lambda d: d[0].update(dedicated_lunch_recipe_id=None), "tup dédié"),
        (lambda d: d[6].update(dedicated_lunch_recipe_id=99), "sunday"),
        (lambda d: d[2].update(dedicated_lunch_recipe_id=123456), "pool tup"),
    ],
)
def test_schema_rejects_incoherences(mutation, fragment):
    pool_map = {i: (i % 2 == 0) for i in range(1, 8)}
    schema = week_plan_schema_for(pool_map, {99})
    dinners = _dinners(pool_map, 99)
    mutation(dinners)
    with pytest.raises(ValidationError, match=fragment):
        schema.model_validate({
            "dinners": dinners, "variety_score": 0.5, "variety_justification": "x",
        })


# ── Préfiltre CODE ───────────────────────────────────────────────────────────


def test_dinner_pool_prefilters(db, clean):
    keep = _recipe(db, "Gardé", batch=True)
    _recipe(db, "Entrée", dish_type="starter")
    _recipe(db, "Pas aimé", verdict=HouseholdVerdict.disliked)
    _recipe(db, "Pas approuvé", status=RecipeStatus.proposed)

    inactive = Equipment(name="Machine à pain test", type="other")
    db.add(inactive)
    db.flush()
    db.add(HouseholdEquipment(household_id=1, equipment_id=inactive.id, active=False))
    db.commit()
    _recipe(db, "Appareil inactif", equipment_id=inactive.id)

    rotated = _recipe(db, "Semaine dernière")
    prev = WeekPlan(
        household_id=1,
        start_date=NEXT_MONDAY - dt.timedelta(days=7),
        end_date=NEXT_MONDAY - dt.timedelta(days=1),
    )
    db.add(prev)
    db.flush()
    db.add(PlannedMeal(plan_id=prev.id, day="monday", recipe_id=rotated.id))
    db.commit()

    ids = {r.id for r in wp.dinner_pool(db, start_date=NEXT_MONDAY)}
    assert keep.id in ids
    assert ids == {keep.id}

    # Le pool tup accepte les entrées et ignore la rotation.
    lunch_ids = {r.id for r in wp.lunch_pool(db)}
    assert {keep.id, rotated.id} <= lunch_ids
    assert any(r.dish_type.value == "starter" for r in wp.lunch_pool(db))


# ── Génération + matérialisation ─────────────────────────────────────────────


class FakeClient:
    """Valide la réponse préparée CONTRE le schéma dynamique du run (comme le vrai)."""

    def __init__(self, dinners_fn):
        self.dinners_fn = dinners_fn

    def structured_call(self, *, schema, **kwargs):
        return schema.model_validate({
            "dinners": self.dinners_fn(),
            "variety_score": 0.9,
            "variety_justification": "protéines alternées",
        })


def _fake_for(pool, lunch_id):
    def dinners():
        out = []
        for i, day in enumerate(WEEK_DAYS):
            r = pool[i]
            lunch = None if r.batch_friendly or day == "sunday" else lunch_id
            out.append({"day": day, "recipe_id": r.id,
                        "dedicated_lunch_recipe_id": lunch, "why": f"pour {day}"})
        return out

    return FakeClient(dinners)


def test_run_week_plan_materializes_leftover_strategy(db, pool):
    plan = wp.run_week_plan(db, start_date=NEXT_MONDAY, client=_fake_for(pool, pool[7].id))

    meals = db.scalars(select(PlannedMeal).where(PlannedMeal.plan_id == plan.id)).all()
    dinners = [m for m in meals if m.meal_type == MealType.dinner]
    lunches = [m for m in meals if m.meal_type == MealType.leftover_lunch]
    assert len(dinners) == 7
    # pool[1] (mardi) et pool[4] (vendredi) ne sont pas batch → tup à J+1.
    assert {(m.day.value, m.leftover_role) for m in lunches} == {
        ("wednesday", LeftoverRole.dedicated_lunch),
        ("saturday", LeftoverRole.dedicated_lunch),
    }
    by_day = {m.day.value: m for m in dinners}
    assert by_day["monday"].leftover_role == LeftoverRole.makes_leftovers
    assert by_day["tuesday"].leftover_role is None
    for lunch in lunches:
        assert lunch.recipe_id == pool[7].id
        source = db.get(PlannedMeal, lunch.source_meal_id)
        assert source.meal_type == MealType.dinner
    assert plan.constraints["dinners"]["monday"] == "pour monday"
    assert float(plan.variety_score) == 0.9


def test_run_week_plan_is_idempotent_unless_forced(db, pool):
    plan1 = wp.run_week_plan(db, start_date=NEXT_MONDAY, client=_fake_for(pool, pool[7].id))
    plan2 = wp.run_week_plan(db, start_date=NEXT_MONDAY, client=_fake_for(pool, pool[7].id))
    assert plan2.id == plan1.id

    plan3 = wp.run_week_plan(
        db, start_date=NEXT_MONDAY, force=True, client=_fake_for(pool, pool[7].id)
    )
    assert plan3.id != plan1.id
    assert db.get(WeekPlan, plan1.id) is None


def test_run_week_plan_requires_seven_candidates(db, clean):
    _recipe(db, "Seul plat", batch=True)
    with pytest.raises(wp.WeekPlanError, match="insuffisant"):
        wp.run_week_plan(db, start_date=NEXT_MONDAY, client=FakeClient(lambda: []))


# ── API retouches ────────────────────────────────────────────────────────────


@pytest.fixture
def api_plan(db, pool):
    plan = wp.run_week_plan(db, start_date=NEXT_MONDAY, client=_fake_for(pool, pool[7].id))
    return plan


def _meal(db, plan, day, meal_type=MealType.dinner):
    return db.scalar(
        select(PlannedMeal).where(
            PlannedMeal.plan_id == plan.id,
            PlannedMeal.day == day,
            PlannedMeal.meal_type == meal_type,
        )
    )


def test_get_plan_and_404(client, db, api_plan):
    resp = client.get(f"/api/plans?start={NEXT_MONDAY}")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["meals"]) == 9  # 7 dîners + 2 tups
    assert data["meals"][0]["meal_type"] == "dinner"
    wednesday = [m for m in data["meals"] if m["day"] == "wednesday"]
    assert [m["meal_type"] for m in wednesday] == ["leftover_lunch", "dinner"]  # chrono
    assert data["variety_justification"] == "protéines alternées"

    missing = client.get(f"/api/plans?start={NEXT_MONDAY + dt.timedelta(days=7)}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["prev_start"] == str(NEXT_MONDAY)

    assert client.get(f"/api/plans?start={NEXT_MONDAY + dt.timedelta(days=1)}").status_code == 422


def test_change_dinner_recales_next_lunch(client, db, api_plan, pool):
    monday = _meal(db, api_plan, "monday")  # batch → pas de tup mardi
    non_batch = pool[4]
    resp = client.patch(f"/api/plans/meals/{monday.id}", json={"recipe_id": non_batch.id})
    # pool[4] sert déjà vendredi — mais une même recette peut être choisie à la
    # main ; seul le moteur l'évite. Le recalage crée le tup de mardi (à choisir).
    assert resp.status_code == 200
    db.expire_all()
    tuesday_lunch = _meal(db, api_plan, "tuesday", MealType.leftover_lunch)
    assert tuesday_lunch is not None
    assert tuesday_lunch.recipe_id is None
    assert tuesday_lunch.source_meal_id == monday.id

    # Retour à un plat batch : la ligne tup tombe.
    resp = client.patch(f"/api/plans/meals/{monday.id}", json={"recipe_id": pool[0].id})
    assert resp.status_code == 200
    db.expire_all()
    assert _meal(db, api_plan, "tuesday", MealType.leftover_lunch) is None


def test_change_meal_guards(client, db, pool):
    past_start = wp.next_monday() - dt.timedelta(days=21)
    past_plan = wp.run_week_plan(db, start_date=past_start, client=_fake_for(pool, pool[7].id))
    meal = _meal(db, past_plan, "monday")
    resp = client.patch(f"/api/plans/meals/{meal.id}", json={"recipe_id": pool[0].id})
    assert resp.status_code == 409

    future = wp.run_week_plan(db, start_date=NEXT_MONDAY, client=_fake_for(pool, pool[7].id))
    dinner = _meal(db, future, "monday")
    starter = _recipe(db, "Salade verte", dish_type="starter")
    assert (
        client.patch(f"/api/plans/meals/{dinner.id}", json={"recipe_id": starter.id}).status_code
        == 422
    )
    lunch = _meal(db, future, "wednesday", MealType.leftover_lunch)
    assert (
        client.patch(f"/api/plans/meals/{lunch.id}", json={"recipe_id": starter.id}).status_code
        == 200
    )


def _by_day(resp):
    return {(m["day"], m["meal_type"]): m for m in resp.json()["meals"]}


def test_swap_dinners_moves_menu_and_recales_tups(client, db, api_plan, pool):
    monday = _meal(db, api_plan, "monday")  # pool[0] batch → pas de tup mardi
    tuesday = _meal(db, api_plan, "tuesday")  # pool[1] non batch → tup mercredi
    resp = client.post(f"/api/plans/meals/{monday.id}/swap", json={"with_meal_id": tuesday.id})
    assert resp.status_code == 200
    meals = _by_day(resp)
    assert meals[("monday", "dinner")]["recipe"]["id"] == pool[1].id
    assert meals[("tuesday", "dinner")]["recipe"]["id"] == pool[0].id
    # La stratégie restes suit son plat : le non-batch part lundi → tup mardi,
    # le batch arrive mardi → la ligne tup de mercredi tombe.
    assert meals[("monday", "dinner")]["leftover_role"] is None
    assert meals[("tuesday", "dinner")]["leftover_role"] == "makes_leftovers"
    assert meals[("tuesday", "leftover_lunch")]["recipe"] is None  # tup à choisir
    assert meals[("tuesday", "leftover_lunch")]["source_meal_id"] == monday.id
    assert ("wednesday", "leftover_lunch") not in meals
    # L'argument du moteur est attaché au plat, pas au jour.
    assert meals[("monday", "dinner")]["why"] == "pour tuesday"
    assert meals[("tuesday", "dinner")]["why"] == "pour monday"


def test_swap_allowed_on_past_days(client, db, pool):
    """✏️ Modifier est bloqué au passé (409) ; l'échange non — on inverse deux
    jours pour refléter ce qui a vraiment été cuisiné."""
    past_start = wp.next_monday() - dt.timedelta(days=21)
    plan = wp.run_week_plan(db, start_date=past_start, client=_fake_for(pool, pool[7].id))
    monday = _meal(db, plan, "monday")  # pool[0] et pool[3] sont batch tous les
    thursday = _meal(db, plan, "thursday")  # deux : aucun tup ne bouge ici
    client.post(f"/api/plans/meals/{monday.id}/free", json={"reason": "restaurant"})

    resp = client.post(f"/api/plans/meals/{monday.id}/swap", json={"with_meal_id": thursday.id})
    assert resp.status_code == 200
    meals = _by_day(resp)
    assert meals[("thursday", "dinner")]["freed"] is True  # l'état « libéré » suit le menu
    assert meals[("thursday", "dinner")]["freed_reason"] == "restaurant"
    assert meals[("monday", "dinner")]["freed"] is False
    assert meals[("monday", "dinner")]["recipe"]["id"] == pool[3].id


def test_swap_guards(client, db, api_plan, pool):
    monday = _meal(db, api_plan, "monday")
    lunch = _meal(db, api_plan, "wednesday", MealType.leftover_lunch)

    def swap(target_id):
        return client.post(
            f"/api/plans/meals/{monday.id}/swap", json={"with_meal_id": target_id}
        ).status_code

    assert swap(monday.id) == 422  # le même jour
    assert swap(lunch.id) == 422  # un midi ne s'échange pas
    assert swap(999999) == 404

    other_week = wp.run_week_plan(
        db, start_date=NEXT_MONDAY - dt.timedelta(days=7), client=_fake_for(pool, pool[7].id)
    )
    assert swap(_meal(db, other_week, "monday").id) == 422  # d'une semaine à l'autre


def test_free_and_unfree_meal(client, db, api_plan):
    meal = _meal(db, api_plan, "thursday")
    resp = client.post(
        f"/api/plans/meals/{meal.id}/free",
        json={"reason": "restaurant", "comment": "anniversaire"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["freed"] is True
    assert body["freed_reason"] == "restaurant"
    assert body["recipe"] is not None  # réversible : la recette reste

    resp = client.post(f"/api/plans/meals/{meal.id}/unfree")
    assert resp.json()["freed"] is False
    assert resp.json()["freed_reason"] is None


def test_suggestions_exclude_current_week(client, db, api_plan, pool):
    extra = [_recipe(db, f"Hors semaine {i}", batch=True) for i in range(5)]
    meal = _meal(db, api_plan, "monday")
    resp = client.get(f"/api/plans/meals/{meal.id}/suggestions")
    assert resp.status_code == 200
    ids = [s["id"] for s in resp.json()]
    assert len(ids) == 4
    assert set(ids) <= {r.id for r in extra}  # tout le pool initial sert déjà cette semaine
