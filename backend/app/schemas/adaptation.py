"""Schéma de sortie IA `RecipeAdaptation` (docs/05, 15 §1-3) — jugement par profil.

Un appel par membre (+ un pour le foyer), au moment où la recette entre en
bibliothèque ou quand la fiche / le profil change — jamais à l'ouverture d'Adapter.
`suitability` alimente les badges par personne ; la cohérence verdict ↔ contenu est
validée ici pour que le retry borné du client corrige le modèle.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SubstitutionCategory = Literal["safety", "nutrition", "taste", "availability"]


class Substitution(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(
        alias="from", description="L'ingrédient tel qu'il apparaît dans la recette"
    )
    to: str = Field(description="Le remplacement précis")
    reason: str = Field(description="Pourquoi, concret et lisible par le foyer")
    category: SubstitutionCategory


class ModifiedStep(BaseModel):
    position: int = Field(description="Numéro de l'étape d'origine dont l'instruction change")
    instruction: str = Field(description="Instruction complète réécrite")


class RecipeAdaptation(BaseModel):
    suitability: Literal["ok", "adaptable", "not_ok"]
    justification: str = Field(description="1-2 phrases en français expliquant le verdict")
    substitutions: list[Substitution] = Field(default_factory=list)
    modified_steps: list[ModifiedStep] = Field(default_factory=list)
    warnings: list[str] = Field(
        default_factory=list,
        description="Avertissements résiduels au moment de cuisiner (pas des redites)",
    )

    @model_validator(mode="after")
    def _coherent(self) -> "RecipeAdaptation":
        has_changes = bool(self.substitutions or self.modified_steps)
        if self.suitability == "ok" and has_changes:
            raise ValueError(
                "suitability 'ok' = bonne telle quelle : aucune substitution ni étape "
                "modifiée. Si des ajustements sont nécessaires, réponds 'adaptable'."
            )
        if self.suitability == "adaptable" and not has_changes:
            raise ValueError(
                "suitability 'adaptable' exige au moins une substitution ou une étape "
                "modifiée. Si la recette est bonne telle quelle, réponds 'ok'."
            )
        if self.suitability == "not_ok" and has_changes:
            raise ValueError(
                "suitability 'not_ok' = refus explicite : ne propose ni substitution "
                "ni étape modifiée (jamais de bricolage)."
            )
        return self
