"""Création par brief (F1 voie 2) : nom + brief et/ou photos → fiche « À relire »."""

import io
import json

import pytest
from sqlalchemy import select

from app.db.models import Recipe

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
    assert no_pipeline == [body["id"]]  # le pipeline est bien déclenché

    # L'appel est parti sur l'alias TEXTE, voie tool_choice auto.
    request = httpx_mock.get_requests()[0]
    payload = json.loads(request.content)
    assert payload["model"] == "test/text"
    assert payload["tool_choice"] == "auto"

    detail = client.get(f"/api/recipes/{body['id']}").json()
    assert detail["origin"] == "brief"
    assert detail["status"] == "approved"
    assert detail["needs_review"] is True  # badge « 🆕 À relire »
    assert [i["canonical_name"] for i in detail["ingredients"]] == [
        "lentille corail", "lait de coco",
    ]
    assert detail["equipments"] == ["Autocuiseur"]  # « casserole » filtrée (ustensile)
    assert sorted(detail["tags"]) == ["rapide", "végé"]

    # Marquer relue → le badge tombe.
    client.patch(f"/api/recipes/{body['id']}", json={"reviewed_by": "testeur"})
    assert client.get(f"/api/recipes/{body['id']}").json()["needs_review"] is False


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
