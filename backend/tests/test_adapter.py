"""Résolution Adapter — fusion sans LLM des adaptations stockées (docs/15 §1-2)."""

import pytest
from sqlalchemy import delete, select

from app.db.models import (
    Adaptation,
    AdaptationScope,
    DishType,
    Household,
    HouseholdMember,
    Ingredient,
    MemberState,
    Recipe,
    RecipeIngredient,
    RecipeOrigin,
    RecipeStatus,
    RecipeStep,
    State,
    Suitability,
    Unit,
)
from app.services.adapter import resolve_adaptation
from app.services.pipeline import load_members


def _ingredient(db, name: str) -> Ingredient:
    ing = db.scalars(select(Ingredient).where(Ingredient.canonical_name == name)).first()
    if ing is None:
        ing = Ingredient(canonical_name=name)
        db.add(ing)
        db.flush()
    return ing


@pytest.fixture()
def adapt_setup(db):
    """Trois membres (A enceinte, B objectifs, C refusée) + recette avec adaptations."""
    household = db.scalars(select(Household)).first()
    grossesse = db.scalars(select(State).where(State.key == "grossesse")).one()
    ma = HouseholdMember(household_id=household.id, name="Ada")
    mb = HouseholdMember(household_id=household.id, name="Boris")
    mc = HouseholdMember(household_id=household.id, name="Cléo")
    db.add_all([ma, mb, mc])
    db.flush()
    db.add(MemberState(member_id=ma.id, state_id=grossesse.id))

    recipe = Recipe(
        title="Gratin de chèvre au miel",
        dish_type=DishType.main,
        origin=RecipeOrigin.paper,
        status=RecipeStatus.approved,
        base_servings=4,
    )
    db.add(recipe)
    db.flush()
    db.add_all(
        [
            RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=_ingredient(db, "chèvre").id,
                original_label="200 g de chèvre au lait cru",
                quantity=200,
                unit=Unit.g,
            ),
            RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=_ingredient(db, "crème").id,
                original_label="20 cl de crème entière",
                quantity=20,
                unit=Unit.cl,
            ),
            RecipeStep(recipe_id=recipe.id, position=1, instruction="Préchauffer le four."),
            RecipeStep(
                recipe_id=recipe.id,
                position=2,
                instruction="Déposer le chèvre et enfourner 20 min.",
                duration_min=20,
                safety_alert="Grossesse : cuire le fromage à cœur (> 70 °C).",
            ),
        ]
    )
    db.add_all(
        [
            Adaptation(
                recipe_id=recipe.id,
                scope=AdaptationScope.member,
                member_id=ma.id,
                suitability=Suitability.adaptable,
                justification="Chèvre au lait cru : risque listériose.",
                substitutions=[
                    {
                        "from": "chèvre au lait cru",
                        "to": "chèvre pasteurisé, cuit à cœur",
                        "reason": "Risque de listériose (grossesse)",
                        "category": "safety",
                    }
                ],
                modified_steps=[
                    {"position": 2, "instruction": "Enfourner 25 min : fromage cuit à cœur."}
                ],
                warnings=["Réchauffer les restes à cœur."],
            ),
            Adaptation(
                recipe_id=recipe.id,
                scope=AdaptationScope.member,
                member_id=mb.id,
                suitability=Suitability.adaptable,
                justification="Crème entière défavorable au bilan lipidique.",
                substitutions=[
                    {
                        "from": "crème entière",
                        "to": "crème légère 12 %",
                        "reason": "Moins de graisses saturées",
                        "category": "nutrition",
                    },
                    {
                        "from": "chèvre au lait cru",
                        "to": "chèvre frais doux",
                        "reason": "Goût plus doux",
                        "category": "taste",
                    },
                ],
                warnings=[],
            ),
            Adaptation(
                recipe_id=recipe.id,
                scope=AdaptationScope.member,
                member_id=mc.id,
                suitability=Suitability.not_ok,
                justification="Recette incompatible avec ce profil.",
                substitutions=[],
            ),
            Adaptation(
                recipe_id=recipe.id,
                scope=AdaptationScope.household,
                member_id=None,
                suitability=Suitability.ok,
                justification="Convient au foyer.",
                substitutions=[],
                warnings=["Se congèle bien en portions."],
            ),
        ]
    )
    db.commit()
    yield {"recipe_id": recipe.id, "a": ma, "b": mb, "c": mc}
    db.execute(delete(Adaptation).where(Adaptation.recipe_id == recipe.id))
    db.delete(db.get(Recipe, recipe.id))
    db.execute(
        delete(MemberState).where(MemberState.member_id.in_([ma.id, mb.id, mc.id]))
    )
    for m in (ma, mb, mc):
        db.delete(m)
    db.commit()


def _resolve(db, setup, present, servings=2):
    from app.services.pipeline import _load_full_recipe

    recipe = _load_full_recipe(db, setup["recipe_id"])
    db.refresh(recipe)
    return resolve_adaptation(recipe, load_members(db), present, servings)


def test_fusion_safety_wins_conflict(db, adapt_setup):
    r = _resolve(db, adapt_setup, [adapt_setup["a"].id, adapt_setup["b"].id])

    assert r.ok is True
    subs = {s.from_label: s for s in r.substitutions}
    # Conflit sur le chèvre : la substitution `safety` d'Ada prime sur le goût de Boris.
    assert subs["chèvre au lait cru"].to_label == "chèvre pasteurisé, cuit à cœur"
    assert subs["chèvre au lait cru"].category == "safety"
    assert subs["crème entière"].to_label == "crème légère 12 %"
    assert subs["crème entière"].sources == ["Boris"]
    # Prorata 4 → 2 personnes.
    assert r.factor == 0.5
    quantities = {i.original_label: i.quantity for i in r.ingredients}
    assert quantities["200 g de chèvre au lait cru"] == 100
    assert quantities["20 cl de crème entière"] == 10
    # Substitutions rattachées aux lignes d'ingrédients.
    cheese = next(i for i in r.ingredients if "chèvre" in i.original_label)
    assert cheese.substitution is not None and cheese.substitution.category == "safety"
    # Étape modifiée par l'adaptation sécurité + alerte visible (Ada a un état).
    step2 = next(s for s in r.steps if s.position == 2)
    assert step2.modified and "cuit à cœur" in step2.instruction
    assert step2.safety_alert is not None
    # Warnings fusionnés (membre + foyer), sans doublon.
    assert "Réchauffer les restes à cœur." in r.warnings
    assert "Se congèle bien en portions." in r.warnings


def test_without_safety_member_taste_sub_applies_and_alerts_hidden(db, adapt_setup):
    r = _resolve(db, adapt_setup, [adapt_setup["b"].id], servings=4)

    subs = {s.from_label: s for s in r.substitutions}
    assert subs["chèvre au lait cru"].to_label == "chèvre frais doux"  # pas de conflit
    assert r.factor == 1.0
    step2 = next(s for s in r.steps if s.position == 2)
    assert step2.modified is False  # l'étape sécurité d'Ada ne s'applique pas
    assert step2.safety_alert is None  # aucun présent ne porte d'état sécurité


def test_not_ok_member_refuses_clearly(db, adapt_setup):
    r = _resolve(db, adapt_setup, [adapt_setup["a"].id, adapt_setup["c"].id])

    assert r.ok is False
    assert [x.name for x in r.refusals] == ["Cléo"]
    assert r.refusals[0].justification == "Recette incompatible avec ce profil."
    # Les adaptations des autres présents restent résolues (relecture humaine).
    assert any(s.category == "safety" for s in r.substitutions)


def test_member_without_adaptation_reported_missing(db, adapt_setup):
    new = HouseholdMember(
        household_id=db.scalars(select(Household)).first().id, name="Zoé"
    )
    db.add(new)
    db.commit()
    try:
        r = _resolve(db, adapt_setup, [new.id])
        assert r.missing_members == [new.id]
        assert r.member_verdicts[0].suitability == "unknown"
    finally:
        db.delete(new)
        db.commit()


def test_nobody_present_keeps_recipe_cookable(db, adapt_setup):
    """Personne de coché = « aucune adaptation » : recette d'origine, cuisinable."""
    # L'adaptation du foyer porte ici une substitution : elle ne doit pas non
    # plus s'appliquer sans personne à table.
    household = db.scalars(
        select(Adaptation).where(
            Adaptation.recipe_id == adapt_setup["recipe_id"],
            Adaptation.scope == AdaptationScope.household,
        )
    ).one()
    household.substitutions = [
        {
            "from": "miel",
            "to": "sirop d'érable",
            "reason": "Le foyer préfère l'érable.",
            "category": "taste",
        }
    ]
    db.commit()

    r = _resolve(db, adapt_setup, [], servings=4)

    assert r.ok is True  # rien à refuser : le bouton « passer en cuisine » reste actif
    assert r.member_verdicts == []
    assert r.refusals == []
    assert r.missing_members == []
    # Aucune adaptation appliquée — pas même celle du foyer (bâtie sur les profils).
    assert r.substitutions == []
    assert r.warnings == []
    assert all(i.substitution is None for i in r.ingredients)
    # Les alertes sécurité liées aux états des présents disparaissent…
    assert all(s.safety_alert is None for s in r.steps)
    # …et les étapes reprennent le texte d'origine, portions mises à l'échelle.
    assert all(s.modified is False for s in r.steps)
    assert r.factor == 1.0

    # Dès qu'une personne est cochée, l'adaptation du foyer s'applique de nouveau.
    with_someone = _resolve(db, adapt_setup, [adapt_setup["b"].id], servings=4)
    assert "foyer" in [s for sub in with_someone.substitutions for s in sub.sources]
    assert with_someone.warnings == ["Se congèle bien en portions."]


def test_adapt_endpoint(client, db, adapt_setup):
    a, b = adapt_setup["a"], adapt_setup["b"]
    resp = client.get(
        f"/api/recipes/{adapt_setup['recipe_id']}/adapt",
        params={"member_ids": [a.id, b.id], "servings": 6},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["factor"] == 1.5
    assert {s["category"] for s in body["substitutions"]} == {"safety", "nutrition"}

    resp = client.get(
        f"/api/recipes/{adapt_setup['recipe_id']}/adapt",
        params={"member_ids": [99999]},
    )
    assert resp.status_code == 422

    # Sans `member_ids` : recette d'origine, résolution valide (pas de 422).
    resp = client.get(
        f"/api/recipes/{adapt_setup['recipe_id']}/adapt", params={"servings": 4}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["member_verdicts"] == []
    assert body["substitutions"] == []
