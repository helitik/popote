"""Cron de propositions (F4) : anti-doublon pgvector, insert proposed/ai_suggested,
proposal_meta exposé dans Idées. Le LLM est factice — la logique testée est celle
du code (dedup, filtrage des ids membres, workflow)."""

import pytest
from sqlalchemy import select

from app.db.models import (
    HouseholdMember,
    Recipe,
    RecipeOrigin,
    RecipeStatus,
)
from app.schemas.proposal import ProposalBatch, ProposalCandidate
from app.services import proposals as proposals_svc

DIM = 8


def _vec(*hot: int) -> list[float]:
    v = [0.0] * DIM
    for h in hot:
        v[h] = 1.0
    return v


def _candidate(title: str, **extra) -> dict:
    return {
        "title": title,
        "dish_type": "main",
        "ingredients": [
            {"original_label": "1 courgette", "canonical_name": "courgette"},
        ],
        "steps": [{"position": 1, "instruction": "Cuire."}],
        "why": f"Idée de saison : {title}",
        **extra,
    }


class FakeClient:
    """LLM factice : une fournée fixée + des embeddings orthogonaux contrôlés."""

    def __init__(self, batch: ProposalBatch, vectors: list[list[float]]):
        self.batch = batch
        self.vectors = vectors

    def structured_call(self, **kwargs):
        return self.batch

    def embed(self, texts, *, db=None):
        # ensure_recipe_embeddings vectorise les recettes sans embedding en amont
        # du run ; ici toutes en ont déjà → seul le lot de candidates passe.
        assert len(texts) == len(self.vectors)
        return self.vectors


def _wipe_recipes(db):
    for rid in db.scalars(select(Recipe.id)).all():
        db.delete(db.get(Recipe, rid))  # cascade ORM sur les enfants
    db.commit()


@pytest.fixture
def clean_recipes(db):
    _wipe_recipes(db)  # isolation : des recettes d'autres tests fausseraient le dedup
    yield
    _wipe_recipes(db)


def _seed_recipe(db, title: str, *, status=RecipeStatus.approved, embedding=None, reason=None):
    r = Recipe(
        title=title,
        dish_type="main",
        origin=RecipeOrigin.paper,
        status=status,
        rejection_reason=reason,
        embedding=embedding,
    )
    db.add(r)
    db.commit()
    return r


def test_run_proposals_dedups_and_stores_meta(db, clean_recipes):
    _seed_recipe(db, "Gratin de courgettes", embedding=_vec(0))
    _seed_recipe(
        db, "Poulet aux sardines", status=RecipeStatus.rejected,
        embedding=_vec(1), reason="pas fan de sardines",
    )
    member_id = db.scalar(select(HouseholdMember.id).order_by(HouseholdMember.id))

    batch = ProposalBatch(
        proposals=[
            ProposalCandidate(**_candidate("Gratin de courgettes au chèvre")),  # ≈ existante
            ProposalCandidate(**_candidate("Sardines grillées")),  # ≈ refusée
            ProposalCandidate(
                **_candidate("Wok de légumes", suitable_for=[member_id or 1, 424242])
            ),  # gardée
            ProposalCandidate(**_candidate("Wok de légumes croquants")),  # doublon interne
        ]
    )
    fake = FakeClient(batch, [_vec(0), _vec(1), _vec(2), _vec(2)])

    report = proposals_svc.run_proposals(db, client=fake, count=4)

    assert report.created == ["Wok de légumes"]
    assert len(report.skipped) == 3
    assert not report.errors

    created = db.scalar(select(Recipe).where(Recipe.title == "Wok de légumes"))
    assert created.status == RecipeStatus.proposed
    assert created.origin == RecipeOrigin.ai_suggested
    assert created.embedding is not None
    assert created.proposal_meta["why"].startswith("Idée de saison")
    # Les ids inconnus renvoyés par le LLM sont filtrés.
    assert created.proposal_meta["suitable_for"] == ([member_id] if member_id else [])


def test_ideas_expose_proposal_meta(client, db, clean_recipes):
    r = _seed_recipe(db, "Curry express", status=RecipeStatus.proposed)
    r.origin = RecipeOrigin.ai_suggested
    r.proposal_meta = {"why": "Utilise le placard", "suitable_for": [7], "caveats": ["à relire"]}
    db.commit()

    cards = client.get("/api/ideas").json()
    card = next(c for c in cards if c["id"] == r.id)
    assert card["origin"] == "ai_suggested"
    assert card["why"] == "Utilise le placard"
    assert card["suitable_for"] == [7]
    assert card["caveats"] == ["à relire"]


def test_generate_ideas_enqueues_job(client, stub_background_jobs):
    resp = client.post("/api/ideas/generate", json={"orientation": "plus de poisson"})
    assert resp.status_code == 202
    assert resp.json() == {"job_id": 0}
    assert stub_background_jobs["proposals"] == [{"orientation": "plus de poisson"}]
