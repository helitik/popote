"""Schéma de sortie IA `RecipeExtraction` (docs/05) — seed offline & création par brief.

La validation Pydantic est le filet du structured output : en cas de non-conformité,
l'erreur est renvoyée au modèle (retry borné, cf. app/llm/client.py).
"""

from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

UNIT_VALUES = (
    "g", "kg", "ml", "cl", "l", "piece", "tsp", "tbsp", "pinch",
    "clove", "bunch", "packet", "slice", "glass", "none",
)

# Tolérance d'entrée : unités françaises courantes que le LLM produit malgré la consigne.
_UNIT_ALIASES = {
    "gramme": "g", "grammes": "g", "gr": "g",
    "kilogramme": "kg", "kilo": "kg",
    "litre": "l", "litres": "l",
    "centilitre": "cl", "centilitres": "cl",
    "millilitre": "ml", "millilitres": "ml",
    "pièce": "piece", "pièces": "piece", "unité": "piece", "unite": "piece",
    "c. à café": "tsp", "c.à.c": "tsp", "cac": "tsp", "cc": "tsp",
    "cuillère à café": "tsp", "cuillere a cafe": "tsp",
    "c. à soupe": "tbsp", "c.à.s": "tbsp", "cas": "tbsp", "cs": "tbsp",
    "cuillère à soupe": "tbsp", "cuillere a soupe": "tbsp",
    "pincée": "pinch", "pincee": "pinch",
    "gousse": "clove", "gousses": "clove",
    "botte": "bunch", "bottes": "bunch",
    "sachet": "packet", "sachets": "packet", "paquet": "packet",
    "tranche": "slice", "tranches": "slice",
    "verre": "glass", "verres": "glass",
    "": "none",
}


class ExtractedIngredient(BaseModel):
    original_label: str = Field(description="Libellé tel qu'écrit sur la source")
    canonical_name: str = Field(description="Nom normalisé de l'ingrédient (singulier, minuscules)")
    quantity: float | None = None
    unit: str = "none"
    optional: bool = False
    group_label: str | None = None
    confidence: float = Field(default=1.0, ge=0, le=1)

    @field_validator("unit", mode="before")
    @classmethod
    def normalize_unit(cls, v: object) -> str:
        s = str(v or "none").strip().lower()
        s = _UNIT_ALIASES.get(s, s)
        if s not in UNIT_VALUES:
            return "none"
        return s


class ExtractedStep(BaseModel):
    # Alias tolérants : en mode json_object le modèle dévie parfois des noms exacts.
    position: int = Field(validation_alias=AliasChoices("position", "step_number", "number"))
    instruction: str = Field(
        validation_alias=AliasChoices("instruction", "description", "text")
    )
    duration_min: int | None = None
    technique: str | None = None
    safety_alert: str | None = None


class RecipeExtraction(BaseModel):
    title: str
    description: str | None = None
    dish_type: Literal["main", "starter", "apero", "dessert", "cake"]
    base_servings: int | None = None
    prep_time_min: int | None = None
    cook_time_min: int | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    batch_friendly: bool = False
    equipments: list[str] = Field(default_factory=list)
    ingredients: list[ExtractedIngredient]
    steps: list[ExtractedStep]
    tags: list[str] = Field(default_factory=list)
    multi_recipes_in_pdf: bool = False
    uncertain_fields: list[str] = Field(default_factory=list)


class SeedRecipeExtraction(RecipeExtraction):
    """Variante du script de seed : plage de pages dans le PDF source."""

    page_start: int
    page_end: int


class SeedExtractionResult(BaseModel):
    """Sortie d'un appel vision du seed : les recettes trouvées dans le lot de pages."""

    recipes: list[SeedRecipeExtraction]
    notes: str | None = Field(
        default=None, description="Remarques du modèle (pages illisibles, doute de découpage…)"
    )
