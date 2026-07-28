"""Bibliothèque : liste filtrée (type, appareil, recherche sans accents), fiche, photos,
tips — création par brief (F1 voie 2 : nom + brief et/ou photos transitoires) et
workflow de relecture des propositions (Idées : Approuver / Refuser, docs/15 §13).

La recherche couvre titre + ingrédients + tags, insensible aux accents et à la
casse (extension PostgreSQL `unaccent`, activée par la migration initiale).
"""

import base64
import datetime as dt
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db.base import get_db
from app.db.models import (
    AiFunction,
    DishType,
    HouseholdVerdict,
    Ingredient,
    Rating,
    RatingCriterion,
    Recipe,
    RecipeEquipment,
    RecipeIngredient,
    RecipeOrigin,
    RecipePhoto,
    RecipeStatus,
    RecipeTag,
    Tag,
    Tip,
    TipOrigin,
)
from app.llm.client import LlmClient, LlmError
from app.llm.prompts import (
    BRIEF_EXTRACTION_PROMPT_VERSION,
    BRIEF_EXTRACTION_SYSTEM,
    EDIT_PROMPT_VERSION,
    EDIT_SYSTEM,
)
from app.schemas.extraction import RecipeExtraction
from app.services.adapter import AdaptResolution, resolve_adaptation
from app.services.pipeline import enqueue_recipe_pipeline, load_members
from app.services.proposals import enqueue_proposals
from app.services.recipe_write import (
    apply_extraction,
    create_recipe_from_extraction,
    recipe_to_extraction_payload,
)

router = APIRouter(tags=["library"])

PAGE_SIZE_DEFAULT = 9
ALLOWED_PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _unaccent_like(column, needle: str):
    return func.unaccent(func.lower(column)).like(func.unaccent(func.lower(f"%{needle}%")))


def _search_clause(q: str):
    ing = (
        select(RecipeIngredient.id)
        .join(Ingredient, RecipeIngredient.ingredient_id == Ingredient.id)
        .where(
            RecipeIngredient.recipe_id == Recipe.id,
            or_(
                _unaccent_like(Ingredient.canonical_name, q),
                _unaccent_like(RecipeIngredient.original_label, q),
            ),
        )
    )
    tag = (
        select(RecipeTag.id)
        .join(Tag, RecipeTag.tag_id == Tag.id)
        .where(RecipeTag.recipe_id == Recipe.id, _unaccent_like(Tag.label, q))
    )
    return or_(_unaccent_like(Recipe.title, q), exists(ing), exists(tag))


# ── Schémas de sortie ────────────────────────────────────────────────────────


class PhotoOut(BaseModel):
    id: int
    url: str
    is_primary: bool
    caption: str | None
    origin: str


class AdaptationBadge(BaseModel):
    member_id: int | None
    scope: str
    suitability: str
    justification: str | None


class RecipeCard(BaseModel):
    id: int
    title: str
    dish_type: str
    prep_time_min: int | None
    cook_time_min: int | None
    base_servings: int | None
    status: str
    origin: str
    batch_friendly: bool
    household_verdict: str
    photo_url: str | None
    tags: list[str]
    badges: list[AdaptationBadge]
    equilibre: str | None  # note A–E du critère `equilibre`


class RecipeListOut(BaseModel):
    items: list[RecipeCard]
    total: int
    page: int
    pages: int
    counts_by_type: dict[str, int]
    total_all: int


class IngredientOut(BaseModel):
    id: int
    original_label: str
    canonical_name: str
    quantity: float | None
    unit: str
    optional: bool
    group_label: str | None


class StepOut(BaseModel):
    id: int
    position: int
    instruction: str
    duration_min: int | None
    technique: str | None
    safety_alert: str | None


class TipOut(BaseModel):
    id: int
    content: str
    origin: str
    added_on: dt.date | None


class RatingOut(BaseModel):
    criterion_key: str
    criterion_label: str
    scale: str
    domain: str
    value: str
    justification: str | None


class RecipeDetail(RecipeCard):
    description: str | None
    difficulty: str | None
    rejection_reason: str | None
    approved_at: dt.datetime | None
    approved_by: str | None
    page_start: int | None
    page_end: int | None
    ingredients: list[IngredientOut]
    steps: list[StepOut]
    tips: list[TipOut]
    photos: list[PhotoOut]
    equipments: list[str]
    ratings: list[RatingOut]


def _equilibre_map(db: Session, recipe_ids: list[int]) -> dict[int, str]:
    """Note A–E du critère `equilibre` par recette (résumé affiché sur les cartes)."""
    if not recipe_ids:
        return {}
    rows = db.execute(
        select(Rating.recipe_id, Rating.value)
        .join(RatingCriterion, Rating.criterion_id == RatingCriterion.id)
        .where(RatingCriterion.key == "equilibre", Rating.recipe_id.in_(recipe_ids))
    )
    return {recipe_id: value for recipe_id, value in rows}


def _card(recipe: Recipe, equilibre: str | None = None) -> RecipeCard:
    primary = next((p for p in recipe.photos if p.is_primary), None) or (
        recipe.photos[0] if recipe.photos else None
    )
    return RecipeCard(
        id=recipe.id,
        title=recipe.title,
        dish_type=recipe.dish_type.value,
        prep_time_min=recipe.prep_time_min,
        cook_time_min=recipe.cook_time_min,
        base_servings=recipe.base_servings,
        status=recipe.status.value,
        origin=recipe.origin.value,
        batch_friendly=recipe.batch_friendly,
        household_verdict=recipe.household_verdict.value,
        photo_url=primary.url if primary else None,
        tags=[rt.tag.label for rt in recipe.tags],
        badges=[
            AdaptationBadge(
                member_id=a.member_id,
                scope=a.scope.value,
                suitability=a.suitability.value,
                justification=a.justification,
            )
            for a in recipe.adaptations
        ],
        equilibre=equilibre,
    )


_CARD_OPTIONS = (
    selectinload(Recipe.photos),
    selectinload(Recipe.tags).selectinload(RecipeTag.tag),
    selectinload(Recipe.adaptations),
)


@router.get("/recipes", response_model=RecipeListOut)
def list_recipes(
    dish_type: DishType | None = None,
    equipment_id: int | None = None,
    q: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=60),
    db: Session = Depends(get_db),
):
    # La bibliothèque ne montre que les approuvées : les `proposed` vivent dans
    # Idées, les `rejected` restent en base pour mémoire (motif de refus).
    base = select(Recipe).where(Recipe.status == RecipeStatus.approved)
    if equipment_id is not None:
        base = base.where(
            exists(
                select(RecipeEquipment.id).where(
                    RecipeEquipment.recipe_id == Recipe.id,
                    RecipeEquipment.equipment_id == equipment_id,
                )
            )
        )
    if q:
        base = base.where(_search_clause(q.strip()))

    filtered = base.where(Recipe.dish_type == dish_type) if dish_type else base
    total = db.scalar(select(func.count()).select_from(filtered.subquery())) or 0
    pages = max(1, -(-total // page_size))
    page = min(page, pages)

    rows = db.scalars(
        filtered.options(*_CARD_OPTIONS)
        .order_by(Recipe.created_at.desc(), Recipe.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    # Compteurs des chips : par type, sur l'ensemble des approuvées
    # (indépendants des filtres — maquette).
    count_rows = db.execute(
        select(Recipe.dish_type, func.count())
        .where(Recipe.status == RecipeStatus.approved)
        .group_by(Recipe.dish_type)
    )
    counts: dict[DishType, int] = {row[0]: row[1] for row in count_rows}
    counts_by_type = {t.value: counts.get(t, 0) for t in DishType}

    equilibres = _equilibre_map(db, [r.id for r in rows])
    return RecipeListOut(
        items=[_card(r, equilibres.get(r.id)) for r in rows],
        total=total,
        page=page,
        pages=pages,
        counts_by_type=counts_by_type,
        total_all=sum(counts_by_type.values()),
    )


def _load_recipe(db: Session, recipe_id: int) -> Recipe:
    recipe = db.scalars(
        select(Recipe)
        .where(Recipe.id == recipe_id)
        .options(
            *_CARD_OPTIONS,
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            selectinload(Recipe.steps),
            selectinload(Recipe.tips),
            selectinload(Recipe.equipments).selectinload(RecipeEquipment.equipment),
        )
    ).first()
    if recipe is None:
        raise HTTPException(404, "Recette introuvable")
    return recipe


@router.get("/recipes/{recipe_id}", response_model=RecipeDetail)
def get_recipe(recipe_id: int, db: Session = Depends(get_db)):
    recipe = _load_recipe(db, recipe_id)
    ratings = db.execute(
        select(Rating, RatingCriterion)
        .join(RatingCriterion, Rating.criterion_id == RatingCriterion.id)
        .where(Rating.recipe_id == recipe.id)
        .order_by(RatingCriterion.id)
    ).all()
    equilibre = next((r.value for r, c in ratings if c.key == "equilibre"), None)
    card = _card(recipe, equilibre)
    return RecipeDetail(
        **card.model_dump(),
        description=recipe.description,
        difficulty=recipe.difficulty.value if recipe.difficulty else None,
        rejection_reason=recipe.rejection_reason,
        approved_at=recipe.approved_at,
        approved_by=recipe.approved_by,
        page_start=recipe.page_start,
        page_end=recipe.page_end,
        ingredients=[
            IngredientOut(
                id=ri.id,
                original_label=ri.original_label,
                canonical_name=ri.ingredient.canonical_name,
                quantity=float(ri.quantity) if ri.quantity is not None else None,
                unit=ri.unit.value,
                optional=ri.optional,
                group_label=ri.group_label,
            )
            for ri in recipe.ingredients
        ],
        steps=[
            StepOut(
                id=s.id,
                position=s.position,
                instruction=s.instruction,
                duration_min=s.duration_min,
                technique=s.technique,
                safety_alert=s.safety_alert,
            )
            for s in recipe.steps
        ],
        tips=[
            TipOut(id=t.id, content=t.content, origin=t.origin.value, added_on=t.added_on)
            for t in recipe.tips
        ],
        photos=[
            PhotoOut(
                id=p.id, url=p.url, is_primary=p.is_primary,
                caption=p.caption, origin=p.origin.value,
            )
            for p in recipe.photos
        ],
        equipments=[re_.equipment.name for re_ in recipe.equipments],
        ratings=[
            RatingOut(
                criterion_key=c.key,
                criterion_label=c.label,
                scale=c.scale,
                domain=c.domain.value,
                value=r.value,
                justification=r.justification,
            )
            for r, c in ratings
        ],
    )


class RecipePatch(BaseModel):
    batch_friendly: bool | None = None
    household_verdict: HouseholdVerdict | None = None  # 👍/👎 de la popin de fin


@router.patch("/recipes/{recipe_id}", response_model=RecipeCard)
def patch_recipe(recipe_id: int, payload: RecipePatch, db: Session = Depends(get_db)):
    recipe = _load_recipe(db, recipe_id)
    if payload.batch_friendly is not None:
        recipe.batch_friendly = payload.batch_friendly
    if payload.household_verdict is not None:
        recipe.household_verdict = payload.household_verdict
    return _card(recipe, _equilibre_map(db, [recipe.id]).get(recipe.id))


# ── Création par brief (F1 voie 2) ───────────────────────────────────────────


class BriefCreateOut(BaseModel):
    id: int
    title: str
    dish_type: str
    ingredient_count: int
    uncertain_fields: list[str]
    photo_analyzed: bool
    pipeline_job_id: int | None = None  # notation + adaptations lancées à la création


@router.post("/recipes", response_model=BriefCreateOut, status_code=201)
def create_recipe_by_brief(
    name: str | None = Form(default=None, max_length=200),
    brief: str | None = Form(default=None, max_length=4000),
    photos: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    """Brief et/ou photo(s) transitoire(s) → fiche `proposed`, à trancher ensuite
    (Approuver / Éditer / Refuser — fiche ou onglet Idées, docs/15 §13).

    Le nom est optionnel : absent, le LLM titre la fiche d'après le brief.
    Les photos sont un input LLM transitoire, jamais stockées (docs/02 F1).
    Notation + adaptations démarrent DÈS la création (job de fond) : la fiche est
    prête (ou en cours, indicateur côté détail) sans attendre l'approbation.
    """
    name = (name or "").strip()
    brief = (brief or "").strip()
    if not brief and not photos:
        raise HTTPException(422, "Donne un brief et/ou une photo du livre")
    if len(photos) > 4:
        raise HTTPException(422, "4 photos maximum")

    settings = get_settings()
    text = f"Nom de la recette : {name}\n" if name else ""
    if brief:
        text += f"Brief : {brief}\n"
    text += "Rédige la fiche structurée complète."
    content: list[dict] | str = text
    if photos:
        parts: list[dict] = [{"type": "text", "text": text}]
        for photo in photos:
            suffix = Path(photo.filename or "photo.jpg").suffix.lower()
            if suffix not in ALLOWED_PHOTO_SUFFIXES:
                raise HTTPException(422, f"Format non supporté ({suffix}) — jpg, png ou webp")
            raw = base64.b64encode(photo.file.read()).decode()
            mime = "image/png" if suffix == ".png" else "image/jpeg"
            parts.append(
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{raw}"}}
            )
        content = parts

    try:
        extraction = LlmClient().structured_call(
            function=AiFunction.extraction,
            schema=RecipeExtraction,
            messages=[
                {"role": "system", "content": BRIEF_EXTRACTION_SYSTEM},
                {"role": "user", "content": content},
            ],
            model=settings.litellm_model_image if photos else None,
            use_tool=not photos,
            prompt_version=BRIEF_EXTRACTION_PROMPT_VERSION,
            db=db,
        )
    except LlmError as e:
        raise HTTPException(502, f"La rédaction de la fiche a échoué : {e}") from e

    recipe = create_recipe_from_extraction(db, extraction, origin=RecipeOrigin.brief)
    db.commit()  # le pipeline tourne dans une autre session : la fiche doit être visible
    job = enqueue_recipe_pipeline(recipe.id, recipe.title)
    return BriefCreateOut(
        id=recipe.id,
        title=recipe.title,
        dish_type=recipe.dish_type.value,
        ingredient_count=len(recipe.ingredients),
        uncertain_fields=extraction.uncertain_fields,
        photo_analyzed=bool(photos),
        pipeline_job_id=job.id,
    )


# ── Idées : propositions à trancher (briefs, puis candidates du cron) ────────


class IdeaCard(BaseModel):
    id: int
    title: str
    dish_type: str
    origin: str  # distingue visuellement `brief` des candidates `ai_suggested`
    created_at: dt.datetime
    # Candidates du cron uniquement (proposal_meta) : le « pourquoi » et à qui
    # ça convient, la matière de la relecture humaine.
    why: str | None = None
    suitable_for: list[int] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


def _idea_card(r: Recipe) -> IdeaCard:
    meta = r.proposal_meta or {}
    return IdeaCard(
        id=r.id,
        title=r.title,
        dish_type=r.dish_type.value,
        origin=r.origin.value,
        created_at=r.created_at,
        why=meta.get("why"),
        suitable_for=meta.get("suitable_for") or [],
        caveats=meta.get("caveats") or [],
    )


@router.get("/ideas", response_model=list[IdeaCard])
def list_ideas(db: Session = Depends(get_db)):
    """Recettes `proposed` non tranchées, les plus récentes d'abord."""
    rows = db.scalars(
        select(Recipe)
        .where(Recipe.status == RecipeStatus.proposed)
        .order_by(Recipe.created_at.desc(), Recipe.id.desc())
    ).all()
    return [_idea_card(r) for r in rows]


class GenerateIdeasIn(BaseModel):
    orientation: str | None = Field(default=None, max_length=500)


class GenerateIdeasOut(BaseModel):
    job_id: int


@router.post("/ideas/generate", response_model=GenerateIdeasOut, status_code=202)
def generate_ideas(payload: GenerateIdeasIn | None = None):
    """« ✨ Demander d'autres idées » : même fournée que le cron hebdo, en job de
    fond, avec une orientation optionnelle du foyer. Suivi via /api/admin/jobs."""
    orientation = (payload.orientation if payload else None) or None
    job = enqueue_proposals(orientation=orientation)
    return GenerateIdeasOut(job_id=job.id)


class ApproveIn(BaseModel):
    approved_by: str | None = Field(default=None, max_length=80)  # prénom optionnel


@router.post("/recipes/{recipe_id}/approve", response_model=RecipeCard)
def approve_recipe(
    recipe_id: int, payload: ApproveIn | None = None, db: Session = Depends(get_db)
):
    """`proposed` → `approved` : la recette entre en bibliothèque. Le pipeline
    notation + adaptations part ici pour toutes les origines SAUF `brief`, qui
    l'a déjà lancé à la création — évite une double génération (déterministe,
    sans course avec le job de création)."""
    recipe = _load_recipe(db, recipe_id)
    if recipe.status != RecipeStatus.proposed:
        raise HTTPException(409, f"Recette déjà tranchée (statut {recipe.status.value})")
    recipe.status = RecipeStatus.approved
    recipe.approved_at = dt.datetime.now(dt.UTC)
    recipe.approved_by = ((payload.approved_by if payload else None) or "").strip() or "foyer"
    db.commit()  # le job tourne dans une autre session : le statut doit être visible
    if recipe.origin != RecipeOrigin.brief:
        enqueue_recipe_pipeline(recipe.id, recipe.title)
    return _card(recipe, _equilibre_map(db, [recipe.id]).get(recipe.id))


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)  # motif optionnel


@router.post("/recipes/{recipe_id}/reject", response_model=RecipeCard)
def reject_recipe(
    recipe_id: int, payload: RejectIn | None = None, db: Session = Depends(get_db)
):
    """`proposed` → `rejected` (+ motif optionnel). Aucun appel LLM."""
    recipe = _load_recipe(db, recipe_id)
    if recipe.status != RecipeStatus.proposed:
        raise HTTPException(409, f"Recette déjà tranchée (statut {recipe.status.value})")
    recipe.status = RecipeStatus.rejected
    recipe.rejection_reason = ((payload.reason if payload else None) or "").strip() or None
    return _card(recipe, _equilibre_map(db, [recipe.id]).get(recipe.id))


# ── Adapter : résolution SANS LLM (F3, docs/15 §1-2) ─────────────────────────


@router.get("/recipes/{recipe_id}/adapt", response_model=AdaptResolution)
def adapt_recipe(
    recipe_id: int,
    member_ids: list[int] = Query(default_factory=list),
    servings: int = Query(default=2, ge=1, le=16),
    db: Session = Depends(get_db),
):
    """Choix « qui mange » (éphémère) + portions → fusion des adaptations stockées.

    Aucun appel LLM : union des substitutions des présents (`safety` prime en
    conflit), prorata des quantités, refus clair si un présent est `not_ok`.
    Liste vide = personne de coché : aucune adaptation appliquée, recette
    d'origine (portions mises à l'échelle), toujours cuisinable.
    """
    recipe = _load_recipe(db, recipe_id)
    members = load_members(db)
    unknown = set(member_ids) - {m.id for m in members}
    if unknown:
        raise HTTPException(422, f"Membres inconnus : {sorted(unknown)}")
    return resolve_adaptation(recipe, members, member_ids, servings)


# ── Édition de la fiche par prompt (✏️, fonctions transverses docs/02) ───────


class RecipeEditIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


class RecipeEditOut(BaseModel):
    id: int
    title: str
    uncertain_fields: list[str]
    pipeline_job_id: int | None


@router.post("/recipes/{recipe_id}/edit", response_model=RecipeEditOut)
def edit_recipe_by_prompt(recipe_id: int, payload: RecipeEditIn, db: Session = Depends(get_db)):
    """Consigne libre → fiche régénérée + re-notation + re-adaptations (job).

    Sur une recette encore `proposed`, pas de pipeline : il partira à
    l'approbation, sur la fiche éditée.
    """
    recipe = _load_recipe(db, recipe_id)
    current = recipe_to_extraction_payload(recipe)
    try:
        extraction = LlmClient().structured_call(
            function=AiFunction.extraction,
            schema=RecipeExtraction,
            messages=[
                {"role": "system", "content": EDIT_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"Fiche actuelle (JSON) :\n{json.dumps(current, ensure_ascii=False)}\n\n"
                        f"Consigne de modification :\n{payload.prompt.strip()}\n\n"
                        "Renvoie la fiche complète mise à jour."
                    ),
                },
            ],
            prompt_version=EDIT_PROMPT_VERSION,
            db=db,
        )
    except LlmError as e:
        raise HTTPException(502, f"La mise à jour de la fiche a échoué : {e}") from e

    apply_extraction(db, recipe, extraction)
    job = None
    if recipe.status == RecipeStatus.approved:
        db.commit()  # le job tourne dans une autre session
        job = enqueue_recipe_pipeline(recipe.id, recipe.title)
    return RecipeEditOut(
        id=recipe.id,
        title=recipe.title,
        uncertain_fields=extraction.uncertain_fields,
        pipeline_job_id=job.id if job else None,
    )


@router.put("/recipes/{recipe_id}", response_model=RecipeEditOut)
def update_recipe_manual(
    recipe_id: int, payload: RecipeExtraction, db: Session = Depends(get_db)
):
    """Formulaire manuel : la fiche est remplacée telle quelle, aucun appel LLM.

    Comme pour l'édition par prompt, la fiche d'une recette approuvée est re-notée
    et re-adaptée en arrière-plan (les ingrédients conditionnent la sécurité par
    profil) ; sur une `proposed`, le pipeline partira à l'approbation.
    """
    if not payload.title.strip():
        raise HTTPException(422, "Le titre est obligatoire")
    recipe = _load_recipe(db, recipe_id)
    apply_extraction(db, recipe, payload)
    job = None
    if recipe.status == RecipeStatus.approved:
        db.commit()  # le job tourne dans une autre session
        job = enqueue_recipe_pipeline(recipe.id, recipe.title)
    return RecipeEditOut(
        id=recipe.id,
        title=recipe.title,
        uncertain_fields=[],
        pipeline_job_id=job.id if job else None,
    )


# ── Photos ───────────────────────────────────────────────────────────────────


@router.post("/recipes/{recipe_id}/photos", response_model=PhotoOut, status_code=201)
def upload_photo(
    recipe_id: int,
    file: UploadFile = File(...),
    caption: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    recipe = _load_recipe(db, recipe_id)
    suffix = Path(file.filename or "photo.jpg").suffix.lower()
    if suffix not in ALLOWED_PHOTO_SUFFIXES:
        raise HTTPException(422, f"Format non supporté ({suffix}) — jpg, png ou webp")
    media_dir = get_settings().media_dir / "recipes" / str(recipe.id)
    media_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{suffix}"
    (media_dir / name).write_bytes(file.file.read())
    photo = RecipePhoto(
        recipe_id=recipe.id,
        url=f"/media/recipes/{recipe.id}/{name}",
        is_primary=not recipe.photos,
        caption=caption,
        origin=TipOrigin.household,
    )
    db.add(photo)
    db.flush()
    return PhotoOut(
        id=photo.id, url=photo.url, is_primary=photo.is_primary,
        caption=photo.caption, origin=photo.origin.value,
    )


@router.delete("/recipes/{recipe_id}/photos/{photo_id}", status_code=204)
def delete_photo(recipe_id: int, photo_id: int, db: Session = Depends(get_db)):
    photo = db.get(RecipePhoto, photo_id)
    if photo is None or photo.recipe_id != recipe_id:
        raise HTTPException(404, "Photo introuvable")
    target = get_settings().media_dir / Path(photo.url).relative_to("/media")
    target.unlink(missing_ok=True)
    db.delete(photo)


# ── Astuces du foyer ─────────────────────────────────────────────────────────


class TipIn(BaseModel):
    content: str = Field(min_length=1)


@router.post("/recipes/{recipe_id}/tips", response_model=TipOut, status_code=201)
def add_tip(recipe_id: int, payload: TipIn, db: Session = Depends(get_db)):
    recipe = _load_recipe(db, recipe_id)
    tip = Tip(
        recipe_id=recipe.id,
        content=payload.content,
        origin=TipOrigin.household,
        added_on=dt.date.today(),
    )
    db.add(tip)
    db.flush()
    return TipOut(id=tip.id, content=tip.content, origin=tip.origin.value, added_on=tip.added_on)


@router.delete("/recipes/{recipe_id}/tips/{tip_id}", status_code=204)
def delete_tip(recipe_id: int, tip_id: int, db: Session = Depends(get_db)):
    tip = db.get(Tip, tip_id)
    if tip is None or tip.recipe_id != recipe_id:
        raise HTTPException(404, "Astuce introuvable")
    db.delete(tip)
