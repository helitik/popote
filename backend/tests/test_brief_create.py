"""Création par brief (F1 voie 2) : brief et/ou photos → fiche `proposed`, puis
Approuver (pipeline) / Refuser (motif, aucun LLM) — workflow Idées, docs/15 §13."""

import io
import json

import pytest
from sqlalchemy import select

from app.db.models import Recipe, RecipeOrigin
from app.schemas.extraction import RecipeExtraction
from app.services.recipe_write import create_recipe_from_extraction

EXTRACTION = {
    "title": "Dahl de lentilles corail au lait de coco",
    "description": "Dahl doux et rapide.",
    "dish_type": "main",
    "base_servings": 4,
    "prep_time_min": 10,
    "cook_time_min": 25,
    "difficulty": "easy",
    "batch_friendly": True,
    "equipments": ["Autocuiseur", "casserole"],
    "ingredients": [
        {
            "original_label": "250 g de lentilles corail",
            "canonical_name": "lentille corail",
            "quantity": 250,
            "unit": "g",
            "optional": False,
            "group_label": None,
            "confidence": 0.98,
        },
        {
            "original_label": "40 cl de lait de coco",
            "canonical_name": "lait de coco",
            "quantity": 40,
            "unit": "cl",
            "optional": False,
            "group_label": None,
            "confidence": 0.95,
        },
    ],
    "steps": [
        {"position": 1, "instruction": "Rincer les lentilles.", "duration_min": 2,
         "technique": None, "safety_alert": None},
        {"position": 2, "instruction": "Cuire 20 min avec le lait de coco.",
         "duration_min": 20, "technique": "cuisson", "safety_alert": None},
    ],
    "tags": ["végé", "rapide"],
    "multi_recipes_in_pdf": False,
    "uncertain_fields": ["cook_time_min"],
}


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


@pytest.fixture()
def no_pipeline(stub_background_jobs):
    """Appels pipeline capturés par le stub autouse (conftest)."""
    return stub_background_jobs["pipeline"]


@pytest.fixture()
def cleanup_recipes(db):
    yield
    ids = db.scalars(select(Recipe.id).where(Recipe.origin == "brief")).all()
    for rid in ids:
        recipe = db.get(Recipe, rid)
        db.delete(recipe)
    db.commit()


def test_create_by_brief_text(client, db, httpx_mock, no_pipeline, cleanup_recipes):
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))

    resp = client.post(
        "/api/recipes",
        data={"name": "Dahl de lentilles corail", "brief": "Réconfortant, rapide, végé."},
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["title"] == EXTRACTION["title"]
    assert body["ingredient_count"] == 2
    assert body["uncertain_fields"] == ["cook_time_min"]
    assert body["photo_analyzed"] is False
    assert no_pipeline == [body["id"]]  # notation + adaptations partent DÈS la création
    assert body["pipeline_job_id"] is not None

    # L'appel est parti sur l'alias TEXTE, voie tool_choice auto.
    request = httpx_mock.get_requests()[0]
    payload = json.loads(request.content)
    assert payload["model"] == "test/text"
    assert payload["tool_choice"] == "auto"

    detail = client.get(f"/api/recipes/{body['id']}").json()
    assert detail["origin"] == "brief"
    assert detail["status"] == "proposed"
    assert [i["canonical_name"] for i in detail["ingredients"]] == [
        "lentille corail", "lait de coco",
    ]
    assert detail["equipments"] == ["Autocuiseur"]  # « casserole » filtrée (ustensile)
    assert sorted(detail["tags"]) == ["rapide", "végé"]

    # Non tranchée : dans Idées, pas dans la bibliothèque.
    ideas = client.get("/api/ideas").json()
    assert [i["id"] for i in ideas if i["id"] == body["id"]] == [body["id"]]
    assert ideas[0]["origin"] == "brief"
    library = client.get("/api/recipes", params={"q": EXTRACTION["title"]}).json()
    assert library["total"] == 0


def test_approve_brief_enters_library_without_re_generating(
    client, db, httpx_mock, no_pipeline, cleanup_recipes
):
    """brief → proposed → approve : la fiche entre en bibliothèque, mais le pipeline
    NE repart PAS (il a déjà tourné à la création) ; approved_at/by renseignés."""
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))
    recipe_id = client.post("/api/recipes", data={"brief": "Un dahl végé."}).json()["id"]
    assert no_pipeline == [recipe_id]  # lancé à la création

    resp = client.post(f"/api/recipes/{recipe_id}/approve")

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert no_pipeline == [recipe_id]  # inchangé : pas de double génération sur un brief

    detail = client.get(f"/api/recipes/{recipe_id}").json()
    assert detail["approved_at"] is not None
    assert detail["approved_by"] == "foyer"
    assert client.get("/api/ideas").json() == []  # tranchée : sortie des Idées
    library = client.get("/api/recipes", params={"q": EXTRACTION["title"]}).json()
    assert library["total"] == 1

    # Déjà tranchée : re-approuver ou refuser est un conflit.
    assert client.post(f"/api/recipes/{recipe_id}/approve").status_code == 409
    assert client.post(f"/api/recipes/{recipe_id}/reject").status_code == 409


def test_reject_stores_reason_without_any_llm_call(
    client, db, httpx_mock, no_pipeline, cleanup_recipes
):
    """brief → reject : motif stocké ; le refus lui-même n'ajoute aucun appel LLM
    (le pipeline de création reste capturé, mais reject n'en déclenche pas de nouveau)."""
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))
    recipe_id = client.post("/api/recipes", data={"brief": "Un dahl végé."}).json()["id"]

    resp = client.post(
        f"/api/recipes/{recipe_id}/reject", json={"reason": "Trop proche du dahl existant"}
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"
    assert no_pipeline == [recipe_id]  # celui de la création ; reject n'en ajoute pas
    assert len(httpx_mock.get_requests()) == 1  # extraction seule : le pipeline est stubbé

    detail = client.get(f"/api/recipes/{recipe_id}").json()
    assert detail["rejection_reason"] == "Trop proche du dahl existant"
    assert client.get("/api/ideas").json() == []
    library = client.get("/api/recipes", params={"q": EXTRACTION["title"]}).json()
    assert library["total"] == 0  # les refusées ne rentrent pas en bibliothèque


def test_approve_cron_candidate_runs_pipeline(client, db, no_pipeline):
    """Candidate du cron (origin `ai_suggested`) : rien à la création, le pipeline
    part À L'APPROBATION — contrairement à un brief (garde sur l'origine)."""
    recipe = create_recipe_from_extraction(
        db, RecipeExtraction(**EXTRACTION), origin=RecipeOrigin.ai_suggested
    )
    db.commit()
    recipe_id = recipe.id
    assert no_pipeline == []  # aucune génération à la création pour une candidate

    try:
        resp = client.post(f"/api/recipes/{recipe_id}/approve")
        assert resp.status_code == 200, resp.text
        assert no_pipeline == [recipe_id]  # notation + adaptations partent à l'approbation
    finally:
        db.delete(db.get(Recipe, recipe_id))  # pas nettoyée par cleanup_recipes (origin ≠ brief)
        db.commit()


def test_create_by_brief_with_photo_uses_vision_alias(
    client, httpx_mock, no_pipeline, cleanup_recipes
):
    httpx_mock.add_response(json=_completion(content=json.dumps(EXTRACTION)))

    resp = client.post(
        "/api/recipes",
        data={"name": "Dahl"},
        files={"photos": ("page.jpg", io.BytesIO(b"fake-jpeg"), "image/jpeg")},
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["photo_analyzed"] is True
    payload = json.loads(httpx_mock.get_requests()[0].content)
    assert payload["model"] == "test/image"  # jamais l'alias texte avec une image
    assert payload["response_format"] == {"type": "json_object"}
    user_msg = payload["messages"][-1]
    kinds = [p["type"] for p in user_msg["content"]]
    assert kinds == ["text", "image_url"]


def test_create_requires_brief_or_photo(client, no_pipeline):
    resp = client.post("/api/recipes", data={"name": "Sans rien"})
    assert resp.status_code == 422
    assert "brief" in resp.json()["detail"]


def test_create_without_name_titles_from_extraction(
    client, httpx_mock, no_pipeline, cleanup_recipes
):
    """Nom optionnel : le titre vient du LLM, le prompt ne contient pas de ligne Nom."""
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))

    resp = client.post("/api/recipes", data={"brief": "Un dahl réconfortant et rapide."})

    assert resp.status_code == 201, resp.text
    assert resp.json()["title"] == EXTRACTION["title"]
    payload = json.loads(httpx_mock.get_requests()[0].content)
    user_text = payload["messages"][-1]["content"]
    assert "Nom de la recette" not in user_text
    assert "Un dahl réconfortant" in user_text
