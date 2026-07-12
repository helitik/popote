"""Schéma de sortie IA `RecipeProposal` (docs/05) — cron hebdo de propositions (F4).

Une candidate est une fiche recette complète (mêmes champs que RecipeExtraction :
elle doit pouvoir entrer en bibliothèque telle quelle à l'approbation) enrichie du
« pourquoi » et de « à qui ça convient », affichés dans l'onglet Idées.
"""

from pydantic import BaseModel, Field, field_validator

from app.schemas.extraction import RecipeExtraction


class ProposalCandidate(RecipeExtraction):
    why: str = Field(
        description="Pourquoi cette idée maintenant : inventaire, saison, objectifs, variété"
    )
    suitable_for: list[int] = Field(
        default_factory=list,
        description="Ids des membres (fournis dans le contexte) à qui la recette convient",
    )
    caveats: list[str] = Field(
        default_factory=list,
        description="Réserves à relire (ex. cuisson à cœur à confirmer pour la grossesse)",
    )

    @field_validator("why")
    @classmethod
    def why_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("`why` est obligatoire : c'est la matière de la relecture humaine")
        return v.strip()


class ProposalBatch(BaseModel):
    proposals: list[ProposalCandidate] = Field(min_length=1)
