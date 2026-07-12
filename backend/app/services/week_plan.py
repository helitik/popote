"""Moteur de planning hebdo (F5, docs/11) — hybride code + LLM.

1. CODE  — préfiltre : approved · dish_type=main · verdict ≠ disliked ·
           réalisable avec l'équipement actif · rotation (recettes de la
           semaine précédente écartées) ; anti-gaspi calculé à la volée
           (ingrédients × inventaire disponible, jamais une note stockée).
2. LLM   — compose les 7 dîners dans ce pool (schéma dynamique contraint,
           cf. app/schemas/week_plan.py).
3. CODE  — matérialise la stratégie restes : dîner batch_friendly →
           `leftover_role=makes_leftovers` (cuisiné en double) ; sinon une
           ligne `planned_meal` à part au jour J+1 (tup dédié, docs/15 §5).

Le cron est idempotent : une semaine déjà générée n'est jamais écrasée sans
`force`. La retouche humaine passe par l'API (modifier / libérer / verdict).
"""

from __future__ import annotations

import datetime as dt
import unicodedata

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db.base import SessionLocal
from app.db.models import (
    AiFunction,
    DishType,
    Household,
    HouseholdEquipment,
    HouseholdVerdict,
    InventoryItem,
    LeftoverRole,
    MealType,
    PlannedMeal,
    Recipe,
    RecipeIngredient,
    RecipeStatus,
    WeekDay,
    WeekPlan,
)
from app.llm.client import LlmClient
from app.llm.prompts import WEEK_PLAN_PROMPT_VERSION, WEEK_PLAN_SYSTEM
from app.schemas.week_plan import WEEK_DAYS, week_plan_schema_for
from app.services.jobs import Job, runner
from app.services.profile_context import household_context
from app.services.proposals import season_context

DAY_INDEX = {d: i for i, d in enumerate(WEEK_DAYS)}


def next_monday(today: dt.date | None = None) -> dt.date:
    """Lundi de la semaine SUIVANTE — la cible du cron hebdo."""
    today = today or dt.date.today()
    return today - dt.timedelta(days=today.weekday()) + dt.timedelta(days=7)


def meal_date(plan_start: dt.date, day: WeekDay | str) -> dt.date:
    key = day.value if isinstance(day, WeekDay) else day
    return plan_start + dt.timedelta(days=DAY_INDEX[key])


# ── Préfiltre CODE (docs/11) ─────────────────────────────────────────────────


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _tokens(s: str) -> set[str]:
    # Singulier naïf (courgettes → courgette) : suffisant pour un signal souple.
    return {t.rstrip("sx") for t in _norm(s).replace("'", " ").split() if len(t) > 2}


def inventory_matches(recipe: Recipe, inventory_labels: list[str]) -> list[str]:
    """Produits disponibles que la recette utilise — le signal anti-gaspi calculé."""
    matches = []
    ingredient_tokens = set()
    for ri in recipe.ingredients:
        if ri.ingredient:
            ingredient_tokens |= _tokens(ri.ingredient.canonical_name)
    for label in inventory_labels:
        if _tokens(label) & ingredient_tokens:
            matches.append(label)
    return matches


def _active_equipment_ids(db: Session) -> set[int]:
    return set(
        db.scalars(
            select(HouseholdEquipment.equipment_id).where(HouseholdEquipment.active.is_(True))
        )
    )


def _equipment_ok(recipe: Recipe, active_ids: set[int]) -> bool:
    return all(re.equipment_id in active_ids for re in recipe.equipments)


def _previous_week_recipe_ids(db: Session, start_date: dt.date) -> set[int]:
    prev = db.scalar(
        select(WeekPlan).where(WeekPlan.start_date == start_date - dt.timedelta(days=7))
    )
    if prev is None:
        return set()
    return set(
        db.scalars(
            select(PlannedMeal.recipe_id).where(
                PlannedMeal.plan_id == prev.id, PlannedMeal.recipe_id.is_not(None)
            )
        )
    )


def _base_query():
    return (
        select(Recipe)
        .where(
            Recipe.status == RecipeStatus.approved,
            Recipe.household_verdict != HouseholdVerdict.disliked,
        )
        .options(
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            selectinload(Recipe.equipments),
            selectinload(Recipe.tags),
        )
        .order_by(Recipe.id)
    )


def dinner_pool(db: Session, *, start_date: dt.date) -> list[Recipe]:
    """approved · main · ≠ 👎 · équipement actif · rotation vs semaine précédente."""
    active = _active_equipment_ids(db)
    rotation = _previous_week_recipe_ids(db, start_date)
    recipes = db.scalars(_base_query().where(Recipe.dish_type == DishType.main)).all()
    return [r for r in recipes if _equipment_ok(r, active) and r.id not in rotation]


def lunch_pool(db: Session) -> list[Recipe]:
    """Candidats tup dédié : plats et entrées approuvés, ≠ 👎, équipement actif.
    Pas de rotation — une salade peut revenir d'une semaine sur l'autre."""
    active = _active_equipment_ids(db)
    recipes = db.scalars(
        _base_query().where(Recipe.dish_type.in_([DishType.main, DishType.starter]))
    ).all()
    return [r for r in recipes if _equipment_ok(r, active)]


# ── Contexte LLM ─────────────────────────────────────────────────────────────


def last_cooked_map(db: Session) -> dict[int, dt.date]:
    rows = db.execute(
        select(PlannedMeal.recipe_id, WeekPlan.start_date)
        .join(WeekPlan, WeekPlan.id == PlannedMeal.plan_id)
        .where(PlannedMeal.recipe_id.is_not(None), PlannedMeal.freed.is_(False))
    ).all()
    out: dict[int, dt.date] = {}
    for recipe_id, start in rows:
        if recipe_id not in out or start > out[recipe_id]:
            out[recipe_id] = start
    return out


def _pool_line(
    r: Recipe, matches: list[str], last_cooked: dt.date | None
) -> str:
    total = (r.prep_time_min or 0) + (r.cook_time_min or 0)
    parts = [
        f"id {r.id} · « {r.title} »",
        f"{total} min" if total else "durée inconnue",
        "batch_friendly" if r.batch_friendly else "PAS batch_friendly (tup dédié à prévoir)",
    ]
    if r.equipments:
        parts.append("appareils : " + ", ".join(re.equipment.name for re in r.equipments))
    if r.tags:
        parts.append("tags : " + ", ".join(t.tag.label for t in r.tags))
    if matches:
        parts.append("inventaire : " + ", ".join(matches))
    if last_cooked:
        parts.append(f"cuisiné la semaine du {last_cooked.isoformat()}")
    return " · ".join(parts)


def _week_plan_user_message(
    db: Session,
    *,
    start_date: dt.date,
    dinners: list[Recipe],
    lunches: list[Recipe],
    orientation: str | None,
) -> str:
    settings = get_settings()
    inventory_labels = list(
        db.scalars(select(InventoryItem.label).where(InventoryItem.available.is_(True)))
    )
    last = last_cooked_map(db)

    dinner_lines = [
        _pool_line(r, inventory_matches(r, inventory_labels), last.get(r.id)) for r in dinners
    ]
    lunch_lines = [
        f"id {r.id} · « {r.title} »" + (" · batch_friendly" if r.batch_friendly else "")
        for r in lunches
    ]

    constraints = [
        f"Soirs de semaine (lundi–jeudi) : {settings.popote_weeknight_max_min} min max "
        "de préparation + cuisson ; les plats plus longs vont du vendredi au dimanche.",
    ]
    if settings.popote_week_budget_eur:
        constraints.append(f"Budget indicatif de la semaine : {settings.popote_week_budget_eur} €.")
    if orientation and orientation.strip():
        constraints.append(f"Consignes du foyer pour cette semaine : {orientation.strip()}")

    parts = [
        household_context(db, include_inventory=True),
        season_context(start_date),
        f"Semaine à composer : du lundi {start_date.isoformat()} au dimanche "
        f"{(start_date + dt.timedelta(days=6)).isoformat()}.",
        "Contraintes :\n- " + "\n- ".join(constraints),
        "POOL DÎNERS (choisis uniquement ces id) :\n- " + "\n- ".join(dinner_lines),
        "POOL TUP pour les midis J+1 (dedicated_lunch_recipe_id) :\n- " + "\n- ".join(lunch_lines),
    ]
    return "\n\n".join(parts)


# ── Génération + matérialisation ─────────────────────────────────────────────


class WeekPlanError(RuntimeError):
    pass


def get_plan(db: Session, start_date: dt.date) -> WeekPlan | None:
    return db.scalar(select(WeekPlan).where(WeekPlan.start_date == start_date))


def run_week_plan(
    db: Session,
    *,
    start_date: dt.date | None = None,
    orientation: str | None = None,
    force: bool = False,
    client: LlmClient | None = None,
) -> WeekPlan:
    """Génère (ou régénère avec `force`) la semaine commençant `start_date`."""
    settings = get_settings()
    start_date = start_date or next_monday()
    if start_date.weekday() != 0:
        raise WeekPlanError(f"{start_date} n'est pas un lundi")

    existing = get_plan(db, start_date)
    if existing is not None:
        if not force:
            return existing  # idempotence du cron
        # Une seule instruction : la self-FK source_meal_id (tup → dîner) est
        # vérifiée en fin de statement, l'ordre de suppression est indifférent.
        db.execute(sa_delete(PlannedMeal).where(PlannedMeal.plan_id == existing.id))
        db.delete(existing)
        db.flush()

    dinners = dinner_pool(db, start_date=start_date)
    if len(dinners) < 7:
        raise WeekPlanError(
            f"Pool de dîners insuffisant ({len(dinners)} candidats après préfiltre) — "
            "il faut au moins 7 plats approuvés réalisables"
        )
    lunches = lunch_pool(db)

    client = client or LlmClient()
    schema = week_plan_schema_for(
        {r.id: r.batch_friendly for r in dinners}, {r.id for r in lunches}
    )
    proposal = client.structured_call(
        function=AiFunction.week_plan,
        schema=schema,
        messages=[
            {"role": "system", "content": WEEK_PLAN_SYSTEM},
            {
                "role": "user",
                "content": _week_plan_user_message(
                    db,
                    start_date=start_date,
                    dinners=dinners,
                    lunches=lunches,
                    orientation=orientation,
                ),
            },
        ],
        prompt_version=WEEK_PLAN_PROMPT_VERSION,
        db=db,
    )

    household = db.scalars(select(Household).order_by(Household.id)).first()
    if household is None:
        raise WeekPlanError("Aucun foyer en base")
    plan = WeekPlan(
        household_id=household.id,
        start_date=start_date,
        end_date=start_date + dt.timedelta(days=6),
        variety_score=proposal.variety_score,
        constraints={
            "prompt_version": WEEK_PLAN_PROMPT_VERSION,
            "orientation": orientation,
            "weeknight_max_min": settings.popote_weeknight_max_min,
            "budget_eur": settings.popote_week_budget_eur,
            "pool_size": len(dinners),
            "dinners": {d.day: d.why for d in proposal.dinners},
            "variety_justification": proposal.variety_justification,
        },
    )
    db.add(plan)
    db.flush()

    batch_map = {r.id: r.batch_friendly for r in dinners}
    by_day = {str(d.day): d for d in proposal.dinners}
    for day in WEEK_DAYS:
        dinner = by_day[day]
        meal = PlannedMeal(
            plan_id=plan.id,
            day=WeekDay(day),
            meal_type=MealType.dinner,
            recipe_id=dinner.recipe_id,
            leftover_role=(
                LeftoverRole.makes_leftovers if batch_map[dinner.recipe_id] else None
            ),
        )
        db.add(meal)
        db.flush()
        if dinner.dedicated_lunch_recipe_id is not None:
            db.add(
                PlannedMeal(
                    plan_id=plan.id,
                    day=WeekDay(WEEK_DAYS[DAY_INDEX[day] + 1]),
                    meal_type=MealType.leftover_lunch,
                    leftover_role=LeftoverRole.dedicated_lunch,
                    recipe_id=dinner.dedicated_lunch_recipe_id,
                    source_meal_id=meal.id,
                )
            )
    db.commit()
    return plan


def enqueue_week_plan(
    *,
    start_date: dt.date | None = None,
    orientation: str | None = None,
    force: bool = False,
) -> Job:
    """Génération de la semaine en arrière-plan (cron hebdo ou déclenchement manuel)."""

    def fn(job: Job) -> None:
        with SessionLocal() as db:
            plan = run_week_plan(db, start_date=start_date, orientation=orientation, force=force)
            job.label = f"Semaine du {plan.start_date.isoformat()}"
        job.advance(done=1, total=1)

    target = (start_date or next_monday()).isoformat()
    return runner.submit("week_plan", f"Génération de la semaine du {target}", fn)
