"""Édition par prompt (✏️) et régénération batch au changement de profil (docs/15 §4)."""

import copy
import json

import pytest
from sqlalchemy import select

from app.db.models import Recipe
from tests.test_brief_create import EXTRACTION, _completion


@pytest.fixture()
def brief_recipe(client, db, httpx_mock, stub_background_jobs):
    """Une recette créée par brief (LLM mocké), supprimée en fin de test."""
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))
    resp = client.post("/api/recipes", data={"name": "Dahl", "brief": "rapide"})
    assert resp.status_code == 201, resp.text
    recipe_id = resp.json()["id"]
    stub_background_jobs["pipeline"].clear()
    yield recipe_id
    recipe = db.get(Recipe, recipe_id)
    if recipe is not None:
        db.delete(recipe)
        db.commit()


def test_edit_by_prompt(client, db, httpx_mock, stub_background_jobs, brief_recipe):
    edited = copy.deepcopy(EXTRACTION)
    edited["title"] = "Dahl de lentilles corail aux échalotes"
    edited["ingredients"][1] = {
        "original_label": "2 échalotes émincées",
        "canonical_name": "échalote",
        "quantity": 2,
        "unit": "piece",
        "optional": False,
        "group_label": None,
        "confidence": 1.0,
    }
    httpx_mock.add_response(json=_completion(tool_args=edited))

    # Recette approuvée : l'édition doit re-noter et re-adapter.
    client.post(f"/api/recipes/{brief_recipe}/approve")
    stub_background_jobs["pipeline"].clear()

    resp = client.post(
        f"/api/recipes/{brief_recipe}/edit",
        json={"prompt": "Remplace le lait de coco par des échalotes"},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == edited["title"]
    assert stub_background_jobs["pipeline"] == [brief_recipe]  # re-notation + re-adaptations

    # Le prompt d'édition embarque la fiche actuelle.
    payload = json.loads(httpx_mock.get_requests()[-1].content)
    assert "Fiche actuelle (JSON)" in payload["messages"][-1]["content"]
    assert "Remplace le lait de coco" in payload["messages"][-1]["content"]

    detail = client.get(f"/api/recipes/{brief_recipe}").json()
    assert detail["title"] == edited["title"]
    assert [i["canonical_name"] for i in detail["ingredients"]] == [
        "lentille corail", "échalote",
    ]


def test_edit_proposed_recipe_defers_pipeline(
    client, httpx_mock, stub_background_jobs, brief_recipe
):
    """Éditer une fiche encore `proposed` ne déclenche pas le pipeline : il
    partira à l'approbation, sur la fiche éditée."""
    httpx_mock.add_response(json=_completion(tool_args=EXTRACTION))

    resp = client.post(
        f"/api/recipes/{brief_recipe}/edit", json={"prompt": "Réduis le sel"}
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["pipeline_job_id"] is None
    assert stub_background_jobs["pipeline"] == []


def test_manual_edit(client, httpx_mock, stub_background_jobs, brief_recipe):
    """PUT /recipes/{id} : fiche remplacée sans LLM ; approuvée → re-notation."""
    client.post(f"/api/recipes/{brief_recipe}/approve")
    stub_background_jobs["pipeline"].clear()

    edited = copy.deepcopy(EXTRACTION)
    edited["title"] = "Dahl corrigé à la main"
    edited["prep_time_min"] = 15
    edited["ingredients"][0]["quantity"] = 300

    resp = client.put(f"/api/recipes/{brief_recipe}", json=edited)

    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Dahl corrigé à la main"
    assert stub_background_jobs["pipeline"] == [brief_recipe]  # re-notation + re-adaptations
    assert len(httpx_mock.get_requests()) == 1  # seul l'appel LLM du brief de la fixture

    detail = client.get(f"/api/recipes/{brief_recipe}").json()
    assert detail["prep_time_min"] == 15
    assert detail["ingredients"][0]["quantity"] == 300


def test_manual_edit_proposed_defers_pipeline_and_requires_title(
    client, stub_background_jobs, brief_recipe
):
    edited = copy.deepcopy(EXTRACTION)

    resp = client.put(f"/api/recipes/{brief_recipe}", json=edited)
    assert resp.status_code == 200, resp.text
    assert resp.json()["pipeline_job_id"] is None
    assert stub_background_jobs["pipeline"] == []

    edited["title"] = "   "
    resp = client.put(f"/api/recipes/{brief_recipe}", json=edited)
    assert resp.status_code == 422


class TestProfileRegen:
    @pytest.fixture()
    def member(self, client):
        resp = client.post("/api/members", json={"name": "Testeuse"})
        assert resp.status_code == 201
        member = resp.json()
        yield member
        client.delete(f"/api/members/{member['id']}")

    def test_member_create_and_delete_trigger_regen(self, client, stub_background_jobs):
        resp = client.post("/api/members", json={"name": "Éphémère"})
        member_id = resp.json()["id"]
        assert len(stub_background_jobs["regen"]) == 1
        client.delete(f"/api/members/{member_id}")
        assert len(stub_background_jobs["regen"]) == 2

    def test_states_change_triggers_regen(self, client, db, stub_background_jobs, member):
        from app.db.models import State

        grossesse = db.scalars(select(State).where(State.key == "grossesse")).one()
        stub_background_jobs["regen"].clear()
        payload = {**{k: member[k] for k in ("name", "diet", "appetite", "free_notes")},
                   "state_ids": [grossesse.id], "goal_ids": []}
        client.put(f"/api/members/{member['id']}", json=payload)
        assert len(stub_background_jobs["regen"]) == 1

    def test_name_change_does_not_trigger_regen(self, client, stub_background_jobs, member):
        stub_background_jobs["regen"].clear()
        payload = {**{k: member[k] for k in ("diet", "appetite", "free_notes")},
                   "name": "Renommée", "state_ids": [], "goal_ids": []}
        client.put(f"/api/members/{member['id']}", json=payload)
        assert stub_background_jobs["regen"] == []
