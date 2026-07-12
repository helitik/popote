"""Profils : nomenclatures, CRUD membres, cohérence toxo↔grossesse, inventaire, équipement."""


def _state_id(client, key):
    noms = client.get("/api/nomenclatures").json()
    return next(s["id"] for s in noms["states"] if s["key"] == key)


def _goal_id(client, key):
    noms = client.get("/api/nomenclatures").json()
    return next(g["id"] for g in noms["health_goals"] if g["key"] == key)


def test_nomenclatures_seeded(client):
    noms = client.get("/api/nomenclatures").json()
    assert {s["key"] for s in noms["states"]} >= {"grossesse", "toxo_non_immunisee", "allaitement"}
    assert len(noms["rating_criteria"]) == 12
    assert {c["domain"] for c in noms["rating_criteria"]} == {"nutrition", "practical", "cost"}
    assert any(e["name"] == "Multi Délices" for e in noms["equipment_catalog"])


def test_member_crud_and_toxo_coherence(client):
    grossesse = _state_id(client, "grossesse")
    toxo = _state_id(client, "toxo_non_immunisee")
    goal = _goal_id(client, "omega3")

    created = client.post(
        "/api/members",
        json={
            "name": "Test A",
            "diet": "omnivore",
            "appetite": "normal",
            "free_notes": "aime le poisson",
            "state_ids": [grossesse, toxo],
            "goal_ids": [goal],
        },
    )
    assert created.status_code == 201, created.text
    member = created.json()
    assert set(member["state_ids"]) == {grossesse, toxo}

    # Décocher grossesse retire la toxo (état révélé sous grossesse).
    updated = client.put(
        f"/api/members/{member['id']}",
        json={
            "name": "Test A",
            "diet": "omnivore",
            "appetite": "normal",
            "free_notes": None,
            "state_ids": [toxo],
            "goal_ids": [],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["state_ids"] == []

    assert client.delete(f"/api/members/{member['id']}").status_code == 204
    assert member["id"] not in [m["id"] for m in client.get("/api/members").json()]


def test_inventory_lifecycle(client):
    item = client.post(
        "/api/household/inventory", json={"label": "Courgettes", "location": "fresh"}
    ).json()
    assert item["available"] is True

    toggled = client.patch(f"/api/household/inventory/{item['id']}", json={"available": False})
    assert toggled.json()["available"] is False

    assert client.delete(f"/api/household/inventory/{item['id']}").status_code == 204


def test_household_equipment_find_or_create_and_toggle(client):
    # Appareil du catalogue seedé → réutilisé, pas dupliqué.
    he = client.post("/api/household/equipment", json={"name": "Four"}).json()
    noms = client.get("/api/nomenclatures").json()
    assert sum(1 for e in noms["equipment_catalog"] if e["name"] == "Four") == 1

    # Nouvel appareil → créé au catalogue.
    new = client.post("/api/household/equipment", json={"name": "Cookeo"}).json()
    assert new["active"] is True

    off = client.patch(f"/api/household/equipment/{new['id']}", json={"active": False})
    assert off.json()["active"] is False

    assert client.delete(f"/api/household/equipment/{he['id']}").status_code == 204
