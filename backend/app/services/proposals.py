"""Cron de propositions (F4, docs/04) — N candidates guidées par le foyer.

Flux : contexte (profils + inventaire + saison + historique + refus passés)
→ LLM (schéma ProposalBatch) → anti-doublon pgvector (vs TOUTE la base, refusées
comprises — une idée refusée ne revient jamais — et entre candidates du lot)
→ insert `status=proposed, origin=ai_suggested` + proposal_meta (why /
suitable_for / caveats). Les candidates rejoignent l'onglet Idées et son
workflow Approuver / Refuser / Éditer ; le pipeline notation + adaptations ne
part qu'à l'approbation (docs/15 §13) — une fournée refusée ne coûte que
l'appel de génération.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import SessionLocal
from app.db.models import (
    AiFunction,
    HouseholdMember,
    PlannedMeal,
    Recipe,
    RecipeOrigin,
    RecipeStatus,
    WeekPlan,
)
from app.llm.client import LlmClient
from app.llm.prompts import PROPOSAL_PROMPT_VERSION, PROPOSAL_SYSTEM
from app.schemas.proposal import ProposalBatch, ProposalCandidate
from app.services.embeddings import ensure_recipe_embeddings, proposal_embedding_text
from app.services.jobs import Job, runner
from app.services.profile_context import household_context
from app.services.recipe_write import create_recipe_from_extraction

_SEASONS = {
    (12, 1, 2): "hiver",
    (3, 4, 5): "printemps",
    (6, 7, 8): "été",
    (9, 10, 11): "automne",
}
_MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]


def season_context(today: dt.date) -> str:
    season = next(s for months, s in _SEASONS.items() if today.month in months)
    return f"Saison : {season} (mois de {_MONTHS_FR[today.month - 1]})."


def _recent_dinner_titles(db: Session, *, weeks: int = 4) -> list[str]:
    """Titres cuisinés récemment (historique planned_meal) — matière à variété."""
    since = dt.date.today() - dt.timedelta(weeks=weeks)
    return list(
        db.execute(
            select(Recipe.title)
            .distinct()
            .join(PlannedMeal, PlannedMeal.recipe_id == Recipe.id)
            .join(WeekPlan, WeekPlan.id == PlannedMeal.plan_id)
            .where(WeekPlan.start_date >= since, PlannedMeal.freed.is_(False))
        ).scalars()
    )


def _proposals_user_message(db: Session, *, count: int, orientation: str | None) -> str:
    members = db.scalars(select(HouseholdMember).order_by(HouseholdMember.id)).all()
    member_ids = " ; ".join(f"{m.id} = {m.name}" for m in members)

    library_titles = db.scalars(
        select(Recipe.title)
        .where(Recipe.status.in_([RecipeStatus.approved, RecipeStatus.proposed]))
        .order_by(Recipe.id)
    ).all()

    rejected = db.execute(
        select(Recipe.title, Recipe.rejection_reason)
        .where(Recipe.status == RecipeStatus.rejected)
        .order_by(Recipe.id.desc())
        .limit(15)
    ).all()

    recent = _recent_dinner_titles(db)

    parts = [
        household_context(db, include_inventory=True),
        season_context(dt.date.today()),
        f"Ids des membres pour `suitable_for` : {member_ids}.",
        "Titres déjà en bibliothèque ou en attente "
        "(à ne PAS reproposer, ni en variante proche) :\n- " + "\n- ".join(library_titles),
    ]
    if recent:
        parts.append(
            "Cuisiné ces dernières semaines (varier par rapport à ça) :\n- " + "\n- ".join(recent)
        )
    if rejected:
        lines = [
            f"« {title} »" + (f" — motif : {reason}" if reason else " — sans motif")
            for title, reason in rejected
        ]
        parts.append("Refus passés (ne JAMAIS y retomber) :\n- " + "\n- ".join(lines))
    if orientation and orientation.strip():
        parts.append(f"Orientation du foyer pour cette fournée : {orientation.strip()}")
    parts.append(f"Propose exactement {count} candidates.")
    return "\n\n".join(parts)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def _nearest_recipe(db: Session, vector: list[float]) -> tuple[str, float] | None:
    """Recette existante la plus proche (toutes, refusées comprises) et sa similarité."""
    dist = Recipe.embedding.cosine_distance(vector)
    row = db.execute(
        select(Recipe.title, dist.label("dist"))
        .where(Recipe.embedding.is_not(None))
        .order_by(dist)
        .limit(1)
    ).first()
    if row is None:
        return None
    return row.title, 1.0 - float(row.dist)


class ProposalReport:
    def __init__(self) -> None:
        self.created: list[str] = []
        self.skipped: list[str] = []  # doublons écartés (trace lisible)
        self.errors: list[str] = []


def run_proposals(
    db: Session,
    *,
    orientation: str | None = None,
    count: int | None = None,
    client: LlmClient | None = None,
) -> ProposalReport:
    settings = get_settings()
    count = count or settings.popote_proposals_count
    client = client or LlmClient()
    report = ProposalReport()

    ensure_recipe_embeddings(db, client)

    batch = client.structured_call(
        function=AiFunction.proposal,
        schema=ProposalBatch,
        messages=[
            {"role": "system", "content": PROPOSAL_SYSTEM},
            {
                "role": "user",
                "content": _proposals_user_message(db, count=count, orientation=orientation),
            },
        ],
        prompt_version=PROPOSAL_PROMPT_VERSION,
        db=db,
    )

    member_ids = set(db.scalars(select(HouseholdMember.id)).all())
    threshold = settings.popote_duplicate_threshold
    vectors = client.embed(
        [
            proposal_embedding_text(c.title, [i.canonical_name for i in c.ingredients])
            for c in batch.proposals
        ],
        db=db,
    )
    kept: list[tuple[ProposalCandidate, list[float]]] = []
    for candidate, vector in zip(batch.proposals, vectors, strict=True):
        nearest = _nearest_recipe(db, vector)
        if nearest and nearest[1] >= threshold:
            report.skipped.append(
                f"« {candidate.title} » ≈ « {nearest[0]} » (sim {nearest[1]:.2f}) — doublon écarté"
            )
            continue
        twin = next((t for t, v in kept if _cosine(vector, v) >= threshold), None)
        if twin is not None:
            report.skipped.append(
                f"« {candidate.title} » ≈ candidate « {twin.title} » du même lot — écartée"
            )
            continue
        kept.append((candidate, vector))

    for candidate, vector in kept:
        try:
            recipe = create_recipe_from_extraction(db, candidate, origin=RecipeOrigin.ai_suggested)
            recipe.embedding = vector
            recipe.proposal_meta = {
                "why": candidate.why,
                "suitable_for": [i for i in candidate.suitable_for if i in member_ids],
                "caveats": candidate.caveats,
            }
            db.commit()
            report.created.append(candidate.title)
        except Exception as e:
            db.rollback()
            report.errors.append(f"« {candidate.title} » : {e}")
    return report


def enqueue_proposals(*, orientation: str | None = None, count: int | None = None) -> Job:
    """Fournée de candidates en arrière-plan (cron hebdo ou « Demander d'autres idées »)."""

    def fn(job: Job) -> None:
        with SessionLocal() as db:
            report = run_proposals(db, orientation=orientation, count=count)
        job.errors.extend(report.errors)
        # Les doublons écartés sont un résultat normal : tracés, pas des erreurs.
        job.errors.extend(report.skipped)
        job.advance(done=len(report.created), total=len(report.created))

    label = "Nouvelles idées de dîners"
    if orientation and orientation.strip():
        label += f" · {orientation.strip()[:60]}"
    return runner.submit("proposals", label, fn)
