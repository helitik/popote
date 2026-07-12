"""Écriture d'une recette depuis une `RecipeExtraction` (création par brief, édition).

Transpose côté app les normalisations du script de seed (scripts/seed/insert.py,
laissé intact — outil offline figé) : dictionnaire d'ingrédients, alias
d'appareils vers le parc du foyer, filtre des ustensiles, tags en minuscules.
"""

from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Difficulty,
    DishType,
    Equipment,
    EquipmentType,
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
from app.schemas.extraction import RecipeExtraction

# Ustensiles/contenants courants que le modèle glisse parfois malgré la consigne.
_UTENSIL_PATTERNS = re.compile(
    r"^(casserole|poele|poêle|sauteuse|saladier|fouet|spatule|couteau|planche|passoire"
    r"|bol|verre|cuillere|cuillère|louche|rouleau|refrigerateur|réfrigérateur|frigo"
    r"|congelateur|congélateur|cocotte|marmite|faitout"
    r"|moule.*|plat .*|ramequin.*|terrine|pot.*|bocaux?|balance)$",
    re.IGNORECASE,
)

# Les briefs nomment parfois l'appareil générique ou concurrent ; le parc fait foi.
_EQUIPMENT_ALIASES = {
    "thermomix": "Monsieur Cuisine",
    "yaourtiere": "Multi Délices",
    "yaourtière": "Multi Délices",
    "robot cuiseur": "Monsieur Cuisine",
}


def _find_or_create_ingredient(db: Session, canonical_name: str) -> Ingredient:
    key = canonical_name.strip().lower()
    ing = db.scalars(select(Ingredient).where(Ingredient.canonical_name == key)).first()
    if ing is None:
        ing = Ingredient(canonical_name=key)
        db.add(ing)
        db.flush()
    return ing


def _find_or_create_equipment(db: Session, name: str) -> Equipment | None:
    key = _EQUIPMENT_ALIASES.get(name.strip().lower(), name.strip())
    if not key or _UTENSIL_PATTERNS.match(key):
        return None
    eq = db.scalars(select(Equipment).where(Equipment.name.ilike(key))).first()
    if eq is None:
        eq = Equipment(name=key, type=EquipmentType.other)
        db.add(eq)
        db.flush()
    return eq


def _find_or_create_tag(db: Session, label: str) -> Tag | None:
    key = label.strip().lower()
    if not key:
        return None
    tag = db.scalars(select(Tag).where(Tag.label == key)).first()
    if tag is None:
        tag = Tag(label=key)
        db.add(tag)
        db.flush()
    return tag


def apply_extraction(db: Session, recipe: Recipe, extraction: RecipeExtraction) -> None:
    """Applique la fiche extraite : champs scalaires + collections REMPLACÉES.

    Les photos, astuces et adaptations ne sont pas touchées (elles n'appartiennent
    pas à la fiche extraite) — les adaptations sont régénérées par le pipeline.
    """
    recipe.title = extraction.title
    recipe.description = extraction.description
    recipe.dish_type = DishType(extraction.dish_type)
    recipe.base_servings = extraction.base_servings
    recipe.prep_time_min = extraction.prep_time_min
    recipe.cook_time_min = extraction.cook_time_min
    recipe.difficulty = Difficulty(extraction.difficulty) if extraction.difficulty else None
    recipe.batch_friendly = extraction.batch_friendly

    recipe.ingredients = [
        RecipeIngredient(
            ingredient_id=_find_or_create_ingredient(db, ei.canonical_name).id,
            original_label=ei.original_label[:240],
            quantity=ei.quantity,
            unit=Unit(ei.unit),
            optional=ei.optional,
            group_label=ei.group_label,
        )
        for ei in extraction.ingredients
    ]
    recipe.steps = [
        RecipeStep(
            position=es.position,
            instruction=es.instruction,
            duration_min=es.duration_min,
            technique=es.technique,
            safety_alert=es.safety_alert,
        )
        for es in extraction.steps
    ]
    equipment_ids: dict[int, None] = {}
    for name in extraction.equipments:
        eq = _find_or_create_equipment(db, name)
        if eq is not None:
            equipment_ids[eq.id] = None
    recipe.equipments = [RecipeEquipment(equipment_id=eid) for eid in equipment_ids]

    tag_ids: dict[int, None] = {}
    for label in extraction.tags:
        tag = _find_or_create_tag(db, label)
        if tag is not None:
            tag_ids[tag.id] = None
    recipe.tags = [RecipeTag(tag_id=tid) for tid in tag_ids]
    db.flush()


def recipe_to_extraction_payload(recipe: Recipe) -> dict:
    """Fiche actuelle au format `RecipeExtraction` — entrée de l'édition par prompt."""
    return {
        "title": recipe.title,
        "description": recipe.description,
        "dish_type": recipe.dish_type.value,
        "base_servings": recipe.base_servings,
        "prep_time_min": recipe.prep_time_min,
        "cook_time_min": recipe.cook_time_min,
        "difficulty": recipe.difficulty.value if recipe.difficulty else None,
        "batch_friendly": recipe.batch_friendly,
        "equipments": [re_.equipment.name for re_ in recipe.equipments],
        "ingredients": [
            {
                "original_label": ri.original_label,
                "canonical_name": ri.ingredient.canonical_name,
                "quantity": float(ri.quantity) if ri.quantity is not None else None,
                "unit": ri.unit.value,
                "optional": ri.optional,
                "group_label": ri.group_label,
            }
            for ri in recipe.ingredients
        ],
        "steps": [
            {
                "position": s.position,
                "instruction": s.instruction,
                "duration_min": s.duration_min,
                "technique": s.technique,
                "safety_alert": s.safety_alert,
            }
            for s in recipe.steps
        ],
        "tags": [rt.tag.label for rt in recipe.tags],
    }


def create_recipe_from_extraction(
    db: Session, extraction: RecipeExtraction, *, origin: RecipeOrigin
) -> Recipe:
    """Recette auto-approuvée (création par brief) — `approved_by` reste vide :
    c'est ce qui porte le badge « 🆕 À relire » (docs/15 §9, relecture = prénom)."""
    recipe = Recipe(
        title=extraction.title,
        dish_type=DishType(extraction.dish_type),
        origin=origin,
        status=RecipeStatus.approved,
        approved_at=dt.datetime.now(dt.UTC),
    )
    db.add(recipe)
    db.flush()
    apply_extraction(db, recipe, extraction)
    return recipe
