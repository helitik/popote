"""Schémas de sortie LLM session 2 : validation = filet du retry borné."""

import pytest
from pydantic import ValidationError

from app.schemas.adaptation import RecipeAdaptation, Substitution
from app.schemas.rating import rating_schema_for

CRITERIA = [("equilibre", "A-E"), ("temps", "minutes"), ("difficulte", "1-5"), ("cout", "€-€€€")]


def _ratings(**values: str) -> dict:
    return {
        "ratings": [
            {"criterion": k, "value": v, "justification": "test"} for k, v in values.items()
        ]
    }


class TestRatingSchema:
    def test_valid_and_normalized(self):
        schema = rating_schema_for(CRITERIA)
        result = schema.model_validate(
            _ratings(equilibre="b", temps="25 min", difficulte="2/5", cout="€€ ")
        )
        by_key = {r.criterion: r.value for r in result.ratings}
        assert by_key == {"equilibre": "B", "temps": "25", "difficulte": "2", "cout": "€€"}

    def test_missing_criterion_rejected(self):
        schema = rating_schema_for(CRITERIA)
        with pytest.raises(ValidationError, match="manquants.*cout"):
            schema.model_validate(_ratings(equilibre="A", temps="10", difficulte="1"))

    def test_unknown_criterion_rejected(self):
        schema = rating_schema_for(CRITERIA)
        payload = _ratings(equilibre="A", temps="10", difficulte="1", cout="€")
        payload["ratings"].append(
            {"criterion": "anti_gaspi", "value": "A", "justification": "hors catalogue"}
        )
        with pytest.raises(ValidationError, match="inconnus.*anti_gaspi"):
            schema.model_validate(payload)

    def test_duplicate_criterion_rejected(self):
        schema = rating_schema_for(CRITERIA)
        payload = _ratings(equilibre="A", temps="10", difficulte="1", cout="€")
        payload["ratings"].append({"criterion": "equilibre", "value": "B", "justification": "x"})
        with pytest.raises(ValidationError, match="double.*equilibre"):
            schema.model_validate(payload)

    def test_out_of_scale_value_rejected(self):
        schema = rating_schema_for(CRITERIA)
        with pytest.raises(ValidationError, match="hors échelle"):
            schema.model_validate(_ratings(equilibre="F", temps="10", difficulte="1", cout="€"))


SUB = {"from": "chèvre au lait cru", "to": "chèvre pasteurisé", "reason": "listériose",
       "category": "safety"}


class TestAdaptationSchema:
    def test_ok_without_changes(self):
        a = RecipeAdaptation.model_validate({"suitability": "ok", "justification": "rien"})
        assert a.substitutions == [] and a.modified_steps == []

    def test_ok_with_substitution_rejected(self):
        with pytest.raises(ValidationError, match="'ok'"):
            RecipeAdaptation.model_validate(
                {"suitability": "ok", "justification": "x", "substitutions": [SUB]}
            )

    def test_adaptable_requires_changes(self):
        with pytest.raises(ValidationError, match="'adaptable'"):
            RecipeAdaptation.model_validate({"suitability": "adaptable", "justification": "x"})

    def test_adaptable_with_modified_step_only(self):
        a = RecipeAdaptation.model_validate(
            {
                "suitability": "adaptable",
                "justification": "cuisson à cœur",
                "modified_steps": [{"position": 4, "instruction": "Cuire à cœur (> 70 °C)."}],
            }
        )
        assert a.modified_steps[0].position == 4

    def test_not_ok_refuses_changes(self):
        with pytest.raises(ValidationError, match="'not_ok'"):
            RecipeAdaptation.model_validate(
                {"suitability": "not_ok", "justification": "x", "substitutions": [SUB]}
            )

    def test_substitution_from_alias(self):
        a = RecipeAdaptation.model_validate(
            {"suitability": "adaptable", "justification": "x", "substitutions": [SUB]}
        )
        sub = a.substitutions[0]
        assert sub.from_ == "chèvre au lait cru"
        assert sub.model_dump(by_alias=True)["from"] == "chèvre au lait cru"
        assert Substitution.model_validate(sub.model_dump(by_alias=True)) == sub
