"""Pipeline d'entrée en bibliothèque (docs/16 session 2, docs/04 F2-F3).

Pour une recette : notation sur les critères ACTIFS du catalogue (propriété
objective de la recette — aucun profil) puis adaptations par membre + foyer
(suitability, substitutions, justifications — le contexte profil est injecté à
l'exécution). Chaque cible est idempotente (delete + réinsert ciblé) et isolée :
l'échec d'un appel n'empêche pas les suivants, le rapport garde la trace.

Choix : l'inventaire N'entre PAS dans le contexte des adaptations — elles sont
stockées durablement, une substitution « dispo » serait périmée au premier
changement d'inventaire (l'anti-gaspi se calcule au planning, docs/15 §6).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.db.base import SessionLocal
from app.db.models import (
    Adaptation,
    AdaptationScope,
    AiFunction,
    HouseholdMember,
    MemberGoal,
    MemberState,
    Rating,
    RatingCriterion,
    Recipe,
    RecipeIngredient,
    RecipeStatus,
    Suitability,
)
from app.llm.client import LlmClient
from app.llm.prompts import (
    ADAPTATION_PROMPT_VERSION,
    ADAPTATION_SYSTEM,
    RATING_PROMPT_VERSION,
    RATING_SYSTEM,
)
from app.schemas.adaptation import RecipeAdaptation
from app.schemas.rating import rating_schema_for
from app.services.jobs import Job, runner
from app.services.profile_context import member_context

_DISH_TYPE_FR = {
    "main": "plat", "starter": "entrée", "apero": "apéro",
    "dessert": "dessert", "cake": "gâteau",
}


@dataclass
class PipelineReport:
    recipe_id: int
    rating_done: bool = False
    adaptations_done: list[str] = field(default_factory=list)  # cibles réussies
    errors: list[str] = field(default_factory=list)


def recipe_to_text(recipe: Recipe) -> str:
    """Rendu texte compact d'une recette pour les prompts (notation, adaptation, édition)."""
    lines = [f"Titre : {recipe.title}"]
    if recipe.description:
        lines.append(f"Description : {recipe.description}")
    meta = [f"Type : {_DISH_TYPE_FR[recipe.dish_type.value]}"]
    if recipe.base_servings:
        meta.append(f"pour {recipe.base_servings} personnes")
    if recipe.prep_time_min:
        meta.append(f"préparation {recipe.prep_time_min} min")
    if recipe.cook_time_min:
        meta.append(f"cuisson {recipe.cook_time_min} min")
    if recipe.difficulty:
        meta.append(f"difficulté {recipe.difficulty.value}")
    lines.append(" · ".join(meta))
    if recipe.equipments:
        lines.append("Appareils : " + ", ".join(e.equipment.name for e in recipe.equipments))
    if recipe.tags:
        lines.append("Tags : " + ", ".join(t.tag.label for t in recipe.tags))
    lines.append("Ingrédients :")
    group = None
    for ri in recipe.ingredients:
        if ri.group_label != group:
            group = ri.group_label
            if group:
                lines.append(f"  [{group}]")
        opt = " (optionnel)" if ri.optional else ""
        lines.append(f"- {ri.original_label}{opt}")
    lines.append("Étapes :")
    for s in recipe.steps:
        lines.append(f"{s.position}. {s.instruction}")
    return "\n".join(lines)


def _load_full_recipe(db: Session, recipe_id: int) -> Recipe | None:
    from app.db.models import RecipeEquipment, RecipeTag

    return db.scalars(
        select(Recipe)
        .where(Recipe.id == recipe_id)
        .options(
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            selectinload(Recipe.steps),
            selectinload(Recipe.equipments).selectinload(RecipeEquipment.equipment),
            selectinload(Recipe.tags).selectinload(RecipeTag.tag),
        )
    ).first()


def load_members(db: Session) -> list[HouseholdMember]:
    return list(
        db.scalars(
            select(HouseholdMember)
            .options(
                selectinload(HouseholdMember.states).selectinload(MemberState.state),
                selectinload(HouseholdMember.goals).selectinload(MemberGoal.goal),
            )
            .order_by(HouseholdMember.id)
        )
    )


def _rate(db: Session, client: LlmClient, recipe: Recipe, text: str) -> None:
    criteria = list(
        db.scalars(
            select(RatingCriterion).where(RatingCriterion.active.is_(True))
            .order_by(RatingCriterion.id)
        )
    )
    crit_lines = "\n".join(f"- `{c.key}` · {c.label} · échelle {c.scale}" for c in criteria)
    schema = rating_schema_for([(c.key, c.scale) for c in criteria])
    result = client.structured_call(
        function=AiFunction.rating,
        schema=schema,
        messages=[
            {"role": "system", "content": RATING_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Critères à noter (clé exacte · libellé · échelle) :\n{crit_lines}\n\n"
                    f"Recette à noter :\n{text}\n\n"
                    "Note chaque critère et réponds avec l'objet JSON demandé."
                ),
            },
        ],
        prompt_version=RATING_PROMPT_VERSION,
        db=db,
    )
    by_key = {c.key: c.id for c in criteria}
    db.execute(delete(Rating).where(Rating.recipe_id == recipe.id))
    for r in result.ratings:
        db.add(
            Rating(
                recipe_id=recipe.id,
                criterion_id=by_key[r.criterion],
                value=r.value,
                justification=r.justification,
            )
        )
    db.commit()


def _adapt_target(
    db: Session,
    client: LlmClient,
    recipe: Recipe,
    text: str,
    *,
    scope: AdaptationScope,
    member: HouseholdMember | None,
    all_members: list[HouseholdMember],
) -> Suitability:
    if scope == AdaptationScope.member and member is not None:
        profile = f'Profil du mangeur (scope "member") :\n{member_context(member)}'
        ask = "Juge cette recette pour CE mangeur"
    else:
        blocks = "\n\n".join(member_context(m) for m in all_members)
        profile = f'Profils du foyer (scope "household") :\n{blocks}'
        ask = (
            "Juge cette recette pour le foyer ENTIER — uniquement les ajustements "
            "communs à tous"
        )
    result = client.structured_call(
        function=AiFunction.adaptation,
        schema=RecipeAdaptation,
        messages=[
            {"role": "system", "content": ADAPTATION_SYSTEM},
            {
                "role": "user",
                "content": f"{profile}\n\nRecette à juger :\n{text}\n\n"
                f"{ask} et réponds avec l'objet JSON demandé.",
            },
        ],
        prompt_version=ADAPTATION_PROMPT_VERSION,
        db=db,
    )
    member_clause = (
        Adaptation.member_id == member.id if member else Adaptation.member_id.is_(None)
    )
    db.execute(
        delete(Adaptation).where(
            Adaptation.recipe_id == recipe.id,
            Adaptation.scope == scope,
            member_clause,
        )
    )
    db.add(
        Adaptation(
            recipe_id=recipe.id,
            scope=scope,
            member_id=member.id if member else None,
            suitability=Suitability(result.suitability),
            justification=result.justification,
            substitutions=[s.model_dump(by_alias=True) for s in result.substitutions],
            modified_steps=[m.model_dump() for m in result.modified_steps] or None,
            warnings=list(result.warnings) or None,
        )
    )
    db.commit()
    return Suitability(result.suitability)


def run_recipe_pipeline(
    db: Session, recipe_id: int, *, client: LlmClient | None = None
) -> PipelineReport:
    """Notation + adaptations (membres puis foyer) d'une recette. Idempotent."""
    report = PipelineReport(recipe_id=recipe_id)
    recipe = _load_full_recipe(db, recipe_id)
    if recipe is None:
        report.errors.append(f"recette {recipe_id} introuvable")
        return report
    client = client or LlmClient()
    text = recipe_to_text(recipe)

    try:
        _rate(db, client, recipe, text)
        report.rating_done = True
    except Exception as e:  # l'échec de la notation n'empêche pas les adaptations
        db.rollback()
        report.errors.append(f"notation : {e}")

    members = load_members(db)
    if not members:
        report.errors.append("aucun membre dans le foyer — adaptations sautées")
        return report
    targets: list[tuple[AdaptationScope, HouseholdMember | None]] = [
        *((AdaptationScope.member, m) for m in members),
        (AdaptationScope.household, None),
    ]
    for scope, member in targets:
        label = member.name if member else "foyer"
        try:
            _adapt_target(
                db, client, recipe, text,
                scope=scope, member=member, all_members=members,
            )
            report.adaptations_done.append(label)
        except Exception as e:
            db.rollback()
            report.errors.append(f"adaptation {label} : {e}")
    return report


# ── Jobs (file in-process, cf. app/services/jobs.py) ─────────────────────────


def enqueue_recipe_pipeline(recipe_id: int, title: str) -> Job:
    """Pipeline d'une recette en arrière-plan (création par brief, édition)."""

    def fn(job: Job) -> None:
        with SessionLocal() as db:
            report = run_recipe_pipeline(db, recipe_id)
        job.errors.extend(report.errors)
        job.advance(done=1, total=1)

    return runner.submit(
        "recipe_pipeline", f"Pipeline recette · {title}", fn, recipe_id=recipe_id
    )


def enqueue_library_regen(reason: str) -> Job:
    """Re-juge toute la bibliothèque approuvée (changement de profil, docs/15 §4)."""

    def fn(job: Job) -> None:
        with SessionLocal() as db:
            ids = list(
                db.scalars(
                    select(Recipe.id)
                    .where(Recipe.status == RecipeStatus.approved)
                    .order_by(Recipe.id)
                )
            )
        job.total = len(ids)
        for done, rid in enumerate(ids, start=1):
            with SessionLocal() as db:
                report = run_recipe_pipeline(db, rid)
            job.errors.extend(f"recette {rid} — {e}" for e in report.errors)
            job.advance(done=done)

    return runner.submit("library_regen", reason, fn)
