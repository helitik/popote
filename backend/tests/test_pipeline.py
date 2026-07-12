"""Pipeline d'entrée en bibliothèque : notation + adaptations, LLM mocké (pytest-httpx)."""

import json
import time

import pytest
from sqlalchemy import delete, select

from app.db.models import (
    Adaptation,
    AdaptationScope,
    DishType,
    Household,
    HouseholdMember,
    MemberState,
    Rating,
    RatingCriterion,
    Recipe,
    RecipeIngredient,
    RecipeOrigin,
    RecipeStatus,
    RecipeStep,
    State,
    Suitability,
)
from app.services.jobs import JobRunner
from app.services.pipeline import run_recipe_pipeline


def _completion(content: str | None = None, tool_args: dict | None = None) -> dict:
    message: dict = {"role": "assistant", "content": content}
    if tool_args is not None:
        message["tool_calls"] = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "emit_result", "arguments": json.dumps(tool_args)},
            }
        ]
    return {
        "choices": [{"message": message}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }


def _rating_payload(db) -> dict:
    criteria = db.scalars(select(RatingCriterion).where(RatingCriterion.active.is_(True))).all()
    values = {"A-E": "B", "minutes": "25", "1-5": "2", "€-€€€": "€€"}
    return {
        "ratings": [
            {"criterion": c.key, "value": values[c.scale], "justification": f"test {c.key}"}
            for c in criteria
        ]
    }


ADAPTABLE = {
    "suitability": "adaptable",
    "justification": "Le fromage doit être pasteurisé et cuit à cœur.",
    "substitutions": [
        {
            "from": "chèvre au lait cru",
            "to": "chèvre pasteurisé, cuit à cœur",
            "reason": "Risque de listériose",
            "category": "safety",
        }
    ],
    "modified_steps": [{"position": 2, "instruction": "Cuire le fromage à cœur (> 70 °C)."}],
    "warnings": ["Réchauffer les restes à cœur."],
}
OK = {"suitability": "ok", "justification": "Convient tel quel.", "substitutions": [],
      "modified_steps": [], "warnings": []}


@pytest.fixture()
def pipeline_setup(db):
    """Deux membres (dont un état sécurité) + une recette approuvée ; nettoyage complet."""
    household = db.scalars(select(Household)).first()
    grossesse = db.scalars(select(State).where(State.key == "grossesse")).one()
    m1 = HouseholdMember(household_id=household.id, name="Alice")
    m2 = HouseholdMember(household_id=household.id, name="Bob")
    db.add_all([m1, m2])
    db.flush()
    db.add(MemberState(member_id=m1.id, state_id=grossesse.id))
    recipe = Recipe(
        title="Gratin de chèvre test",
        dish_type=DishType.main,
        origin=RecipeOrigin.paper,
        status=RecipeStatus.approved,
        base_servings=4,
    )
    db.add(recipe)
    db.flush()
    from app.db.models import Ingredient

    ing = db.scalars(select(Ingredient).where(Ingredient.canonical_name == "chèvre test")).first()
    if ing is None:
        ing = Ingredient(canonical_name="chèvre test")
        db.add(ing)
        db.flush()
    db.add(
        RecipeIngredient(
            recipe_id=recipe.id, ingredient_id=ing.id,
            original_label="200 g de chèvre au lait cru",
        )
    )
    db.add(RecipeStep(recipe_id=recipe.id, position=1, instruction="Assembler le gratin."))
    db.add(RecipeStep(recipe_id=recipe.id, position=2, instruction="Enfourner 30 min."))
    db.commit()
    yield {"recipe": recipe, "members": [m1, m2]}
    db.execute(delete(Rating).where(Rating.recipe_id == recipe.id))
    db.execute(delete(Adaptation).where(Adaptation.recipe_id == recipe.id))
    db.delete(recipe)
    db.execute(delete(MemberState).where(MemberState.member_id.in_([m1.id, m2.id])))
    db.delete(m1)
    db.delete(m2)
    db.commit()


def test_full_pipeline(db, pipeline_setup, httpx_mock):
    recipe = pipeline_setup["recipe"]
    m1, m2 = pipeline_setup["members"]
    httpx_mock.add_response(json=_completion(tool_args=_rating_payload(db)))  # notation
    httpx_mock.add_response(json=_completion(tool_args=ADAPTABLE))  # membre 1 (grossesse)
    httpx_mock.add_response(json=_completion(tool_args=OK))  # membre 2
    httpx_mock.add_response(json=_completion(tool_args=OK))  # foyer

    report = run_recipe_pipeline(db, recipe.id)

    assert report.rating_done and not report.errors
    assert report.adaptations_done == ["Alice", "Bob", "foyer"]
    ratings = db.scalars(select(Rating).where(Rating.recipe_id == recipe.id)).all()
    assert len(ratings) == 12
    adaptations = db.scalars(
        select(Adaptation).where(Adaptation.recipe_id == recipe.id).order_by(Adaptation.id)
    ).all()
    assert [(a.scope, a.member_id) for a in adaptations] == [
        (AdaptationScope.member, m1.id),
        (AdaptationScope.member, m2.id),
        (AdaptationScope.household, None),
    ]
    assert adaptations[0].suitability == Suitability.adaptable
    assert adaptations[0].substitutions[0]["from"] == "chèvre au lait cru"
    assert adaptations[0].substitutions[0]["category"] == "safety"
    assert adaptations[0].modified_steps[0]["position"] == 2


def test_badges_and_equilibre_exposed(db, client, pipeline_setup, httpx_mock):
    recipe = pipeline_setup["recipe"]
    httpx_mock.add_response(json=_completion(tool_args=_rating_payload(db)))
    httpx_mock.add_response(json=_completion(tool_args=ADAPTABLE))
    httpx_mock.add_response(json=_completion(tool_args=OK))
    httpx_mock.add_response(json=_completion(tool_args=OK))
    run_recipe_pipeline(db, recipe.id)

    detail = client.get(f"/api/recipes/{recipe.id}").json()
    assert detail["equilibre"] == "B"
    assert len(detail["ratings"]) == 12
    assert len(detail["badges"]) == 3
    household_badge = next(b for b in detail["badges"] if b["scope"] == "household")
    assert household_badge["suitability"] == "ok"
    member_badges = [b for b in detail["badges"] if b["scope"] == "member"]
    assert sorted(b["suitability"] for b in member_badges) == ["adaptable", "ok"]


def test_pipeline_idempotent(db, pipeline_setup, httpx_mock):
    recipe = pipeline_setup["recipe"]
    for _ in range(2):
        httpx_mock.add_response(json=_completion(tool_args=_rating_payload(db)))
        httpx_mock.add_response(json=_completion(tool_args=ADAPTABLE))
        httpx_mock.add_response(json=_completion(tool_args=OK))
        httpx_mock.add_response(json=_completion(tool_args=OK))
        run_recipe_pipeline(db, recipe.id)

    assert len(db.scalars(select(Rating).where(Rating.recipe_id == recipe.id)).all()) == 12
    assert (
        len(db.scalars(select(Adaptation).where(Adaptation.recipe_id == recipe.id)).all()) == 3
    )


def test_rating_failure_does_not_block_adaptations(db, pipeline_setup, httpx_mock):
    recipe = pipeline_setup["recipe"]
    for _ in range(3):  # llm_max_retries=2 → 3 tentatives de notation invalides
        httpx_mock.add_response(json=_completion(content='{"ratings": []}'))
    httpx_mock.add_response(json=_completion(tool_args=ADAPTABLE))
    httpx_mock.add_response(json=_completion(tool_args=OK))
    httpx_mock.add_response(json=_completion(tool_args=OK))

    report = run_recipe_pipeline(db, recipe.id)

    assert not report.rating_done
    assert any("notation" in e for e in report.errors)
    assert report.adaptations_done == ["Alice", "Bob", "foyer"]
    assert db.scalars(select(Rating).where(Rating.recipe_id == recipe.id)).all() == []
    assert (
        len(db.scalars(select(Adaptation).where(Adaptation.recipe_id == recipe.id)).all()) == 3
    )


def test_job_runner_progress_and_errors():
    runner = JobRunner()

    def work(job):
        job.total = 3
        for i in range(1, 4):
            if i == 2:
                job.errors.append("étape 2 en échec")
            job.advance(done=i)

    job = runner.submit("test", "Job de test", work)
    deadline = time.monotonic() + 5
    while job.status in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.02)
    assert job.status == "done"  # des erreurs partielles ne font pas échouer le job
    assert (job.done, job.total) == (3, 3)
    assert job.errors == ["étape 2 en échec"]


def test_job_runner_crash_marks_failed():
    runner = JobRunner()

    def boom(job):
        raise RuntimeError("crash")

    job = runner.submit("test", "Job qui plante", boom)
    deadline = time.monotonic() + 5
    while job.status in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.02)
    assert job.status == "failed"
    assert any("crash" in e for e in job.errors)
