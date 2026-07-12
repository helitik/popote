"""Schéma de sortie IA `RecipeRating` (docs/05, 10) — notation sur les critères actifs.

La notation est une propriété OBJECTIVE de la recette (indépendante de qui mange) :
valeur + justification par critère du catalogue `rating_criterion`. Le schéma est
construit dynamiquement à partir des critères actifs pour que la validation Pydantic
(complétude, échelles) fasse partie du filet de retry du client LLM.
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field, model_validator


class CriterionRating(BaseModel):
    criterion: str = Field(description="Clé exacte du critère (catalogue)")
    value: str = Field(description="Valeur sur l'échelle du critère (ex. 'B', '25', '2', '€€')")
    justification: str = Field(
        description="1-2 phrases concrètes en français motivant la note"
    )


class RecipeRating(BaseModel):
    ratings: list[CriterionRating]


def _normalize_value(scale: str, value: str) -> str:
    """Normalise une valeur selon l'échelle du critère ; ValueError si inexploitable."""
    v = value.strip()
    if scale == "A-E":
        v = v.upper().rstrip("+-")
        if v not in ("A", "B", "C", "D", "E"):
            raise ValueError(f"attendu une lettre A-E, reçu {value!r}")
        return v
    if scale == "minutes":
        digits = "".join(c for c in v if c.isdigit())
        if not digits:
            raise ValueError(f"attendu un nombre de minutes, reçu {value!r}")
        return digits
    if scale == "1-5":
        m = re.fullmatch(r"([1-5])(?:\s*/\s*5)?", v)
        if not m:
            raise ValueError(f"attendu un entier de 1 à 5, reçu {value!r}")
        return m.group(1)
    if scale == "€-€€€":
        v = v.replace(" ", "")
        if v not in ("€", "€€", "€€€"):
            raise ValueError(f"attendu €, €€ ou €€€, reçu {value!r}")
        return v
    return v  # échelle inconnue du normaliseur : on stocke tel quel (garde-fou humain)


def rating_schema_for(criteria: Sequence[tuple[str, str]]) -> type[RecipeRating]:
    """Variante validée du schéma pour un catalogue donné.

    `criteria` : couples (clé, échelle) des critères ACTIFS. La validation exige
    chaque critère exactement une fois et normalise les valeurs par échelle —
    toute erreur repart au modèle via le retry borné du client.
    """
    scales = dict(criteria)
    allowed = list(scales)

    class ActiveRecipeRating(RecipeRating):
        @model_validator(mode="after")
        def _complete_and_normalized(self) -> "ActiveRecipeRating":
            got = [r.criterion for r in self.ratings]
            unknown = sorted(set(got) - set(allowed))
            if unknown:
                raise ValueError(
                    f"Critères inconnus : {', '.join(unknown)}. "
                    f"Clés autorisées : {', '.join(allowed)}"
                )
            missing = [k for k in allowed if k not in got]
            if missing:
                raise ValueError(f"Critères manquants : {', '.join(missing)}")
            dupes = sorted({k for k in got if got.count(k) > 1})
            if dupes:
                raise ValueError(f"Critères en double : {', '.join(dupes)}")
            errors = []
            for r in self.ratings:
                try:
                    r.value = _normalize_value(scales[r.criterion], r.value)
                except ValueError as e:
                    errors.append(f"{r.criterion} : {e}")
            if errors:
                raise ValueError("Valeurs hors échelle — " + " ; ".join(errors))
            return self

    return ActiveRecipeRating
