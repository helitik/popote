"""Bibliothèque : recherche sans accents, filtres, pagination, fiche, tips, batch_friendly."""

import pytest
from sqlalchemy import select

from app.db.models import (
    DishType,
    Equipment,
    Ingredient,
    Recipe,
    RecipeEquipment,
    RecipeIngredient,
    RecipeOrigin,
    RecipeStatus,
    RecipeStep,
    RecipeTag,
    Tag,
    Unit,
)


@pytest.fixture()
def sample_recipes(db):
    """Trois recettes : un gratin de courgettes (Four), un dessert Multi Délices, un plat."""
    existing = db.scalars(select(Recipe)).all()
    for r in existing:
        db.delete(r)
    db.flush()

    courgette = db.scalars(
        select(Ingredient).where(Ingredient.canonical_name == "courgette")
    ).first() or Ingredient(canonical_name="courgette", category="légume")
    creme = db.scalars(
        select(Ingredient).where(Ingredient.canonical_name == "crème fraîche")
    ).first() or Ingredient(canonical_name="crème fraîche", category="produit laitier")
    db.add_all([courgette, creme])
    db.flush()

    four = db.scalars(select(Equipment).where(Equipment.name == "Four")).one()
    multidelices = db.scalars(select(Equipment).where(Equipment.name == "Multi Délices")).one()
    tag_potager = db.scalars(select(Tag).where(Tag.label == "potager")).first() or Tag(
        label="potager"
    )
    db.add(tag_potager)
    db.flush()

    gratin = Recipe(
        title="Gratin de courgettes, chèvre & basilic",
        dish_type=DishType.main,
        origin=RecipeOrigin.paper,
        status=RecipeStatus.approved,
        base_servings=4,
        prep_time_min=20,
        cook_time_min=35,
        batch_friendly=True,
    )
    gratin.ingredients = [
        RecipeIngredient(
            ingredient_id=courgette.id, original_label="600 g de courgettes",
            quantity=600, unit=Unit.g,
        ),
        RecipeIngredient(
            ingredient_id=creme.id, original_label="20 cl de crème fraîche",
            quantity=20, unit=Unit.cl,
        ),
    ]
    gratin.steps = [
        RecipeStep(position=1, instruction="Préchauffer le four à 200 °C."),
        RecipeStep(
            position=2,
            instruction="Assembler et enfourner.",
            safety_alert="Cuire le fromage à cœur (> 70 °C)",
        ),
    ]
    gratin.equipments = [RecipeEquipment(equipment_id=four.id)]
    gratin.tags = [RecipeTag(tag_id=tag_potager.id)]

    yaourt = Recipe(
        title="Yaourt maison à la vanille",
        dish_type=DishType.dessert,
        origin=RecipeOrigin.paper,
        status=RecipeStatus.approved,
    )
    yaourt.equipments = [RecipeEquipment(equipment_id=multidelices.id)]

    curry = Recipe(
        title="Curry de lentilles corail",
        dish_type=DishType.main,
        origin=RecipeOrigin.paper,
        status=RecipeStatus.approved,
    )
    db.add_all([gratin, yaourt, curry])
    db.commit()
    return {
        "gratin": gratin.id,
        "yaourt": yaourt.id,
        "curry": curry.id,
        "multidelices": multidelices.id,
    }


def test_search_accent_insensitive(client, sample_recipes):
    # Titre, sans accents ni casse.
    out = client.get("/api/recipes", params={"q": "GRATIN"}).json()
    assert [r["id"] for r in out["items"]] == [sample_recipes["gratin"]]
    # Ingrédient avec accents recherché sans accents.
    out = client.get("/api/recipes", params={"q": "creme fraiche"}).json()
    assert [r["id"] for r in out["items"]] == [sample_recipes["gratin"]]
    # Tag.
    out = client.get("/api/recipes", params={"q": "potager"}).json()
    assert [r["id"] for r in out["items"]] == [sample_recipes["gratin"]]


def test_filters_and_counts(client, sample_recipes):
    out = client.get("/api/recipes").json()
    assert out["total_all"] == 3
    assert out["counts_by_type"]["main"] == 2
    assert out["counts_by_type"]["dessert"] == 1

    out = client.get("/api/recipes", params={"dish_type": "main"}).json()
    assert out["total"] == 2

    params = {"equipment_id": sample_recipes["multidelices"]}
    out = client.get("/api/recipes", params=params).json()
    assert [r["id"] for r in out["items"]] == [sample_recipes["yaourt"]]


def test_pagination(client, sample_recipes):
    out = client.get("/api/recipes", params={"page_size": 2}).json()
    assert out["pages"] == 2
    assert len(out["items"]) == 2
    out2 = client.get("/api/recipes", params={"page_size": 2, "page": 2}).json()
    assert len(out2["items"]) == 1


def test_recipe_detail_and_batch_toggle(client, sample_recipes):
    detail = client.get(f"/api/recipes/{sample_recipes['gratin']}").json()
    assert detail["title"].startswith("Gratin")
    assert len(detail["ingredients"]) == 2
    assert detail["steps"][1]["safety_alert"] is not None
    assert detail["equipments"] == ["Four"]
    assert detail["batch_friendly"] is True

    patched = client.patch(
        f"/api/recipes/{sample_recipes['gratin']}", json={"batch_friendly": False}
    ).json()
    assert patched["batch_friendly"] is False


def test_tips_lifecycle(client, sample_recipes):
    tip = client.post(
        f"/api/recipes/{sample_recipes['gratin']}/tips",
        json={"content": "Dégorger les courgettes au sel."},
    ).json()
    assert tip["origin"] == "household"
    detail = client.get(f"/api/recipes/{sample_recipes['gratin']}").json()
    assert len(detail["tips"]) == 1
    assert (
        client.delete(f"/api/recipes/{sample_recipes['gratin']}/tips/{tip['id']}").status_code
        == 204
    )
