"""Planning de semaine (F5) : consultation par semaine (historique ← · courante ·
semaine prévue →), génération en job de fond, retouches — modifier un repas
(recale le déjeuner J+1), échanger les menus de deux jours, libérer / rétablir un
soir. Le verdict 👍/👎 d'un repas passé s'écrit sur la recette via
PATCH /api/recipes/{id} (verdict global, docs/10).
"""

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.base import get_db
from app.db.models import (
    DishType,
    FreedReason,
    InventoryItem,
    LeftoverRole,
    MealType,
    PlannedMeal,
    Recipe,
    RecipeStatus,
    WeekDay,
    WeekPlan,
)
from app.services.week_plan import (
    DAY_INDEX,
    dinner_pool,
    enqueue_week_plan,
    inventory_matches,
    last_cooked_map,
    lunch_pool,
    meal_date,
    next_monday,
)

router = APIRouter(tags=["plans"])


# ── Sorties ──────────────────────────────────────────────────────────────────


class PlanRecipe(BaseModel):
    id: int
    title: str
    dish_type: str
    batch_friendly: bool
    household_verdict: str
    total_time_min: int | None
    photo_url: str | None
    tags: list[str]


class MealOut(BaseModel):
    id: int
    day: str
    date: dt.date
    meal_type: str
    leftover_role: str | None
    freed: bool
    freed_reason: str | None
    comment: str | None
    source_meal_id: int | None
    why: str | None  # argument du moteur (dîners composés par le cron)
    recipe: PlanRecipe | None


class WeekPlanOut(BaseModel):
    id: int
    start_date: dt.date
    end_date: dt.date
    variety_score: float | None
    variety_justification: str | None
    orientation: str | None
    meals: list[MealOut]
    prev_start: dt.date | None  # navigation ← historique
    next_start: dt.date | None  # navigation → semaine prévue


def _plan_recipe(r: Recipe) -> PlanRecipe:
    primary = next((p for p in r.photos if p.is_primary), None) or (
        r.photos[0] if r.photos else None
    )
    total = (r.prep_time_min or 0) + (r.cook_time_min or 0)
    return PlanRecipe(
        id=r.id,
        title=r.title,
        dish_type=r.dish_type.value,
        batch_friendly=r.batch_friendly,
        household_verdict=r.household_verdict.value,
        total_time_min=total or None,
        photo_url=primary.url if primary else None,
        tags=[rt.tag.label for rt in r.tags],
    )


def _meal_out(meal: PlannedMeal, plan: WeekPlan, recipes: dict[int, Recipe]) -> MealOut:
    whys = (plan.constraints or {}).get("dinners", {})
    recipe = recipes.get(meal.recipe_id) if meal.recipe_id else None
    return MealOut(
        id=meal.id,
        day=meal.day.value,
        date=meal_date(plan.start_date, meal.day),
        meal_type=meal.meal_type.value,
        leftover_role=meal.leftover_role.value if meal.leftover_role else None,
        freed=meal.freed,
        freed_reason=meal.freed_reason.value if meal.freed_reason else None,
        comment=meal.comment,
        source_meal_id=meal.source_meal_id,
        why=whys.get(meal.day.value) if meal.meal_type == MealType.dinner else None,
        recipe=_plan_recipe(recipe) if recipe else None,
    )


def _load_plan_meals(db: Session, plan: WeekPlan) -> list[MealOut]:
    meals = db.scalars(
        select(PlannedMeal).where(PlannedMeal.plan_id == plan.id).order_by(PlannedMeal.id)
    ).all()
    recipe_ids = [m.recipe_id for m in meals if m.recipe_id]
    recipes = {
        r.id: r
        for r in db.scalars(
            select(Recipe)
            .where(Recipe.id.in_(recipe_ids))
            .options(selectinload(Recipe.photos), selectinload(Recipe.tags))
        )
    }
    ordered = sorted(
        meals,
        key=lambda m: (DAY_INDEX[m.day.value], 0 if m.meal_type == MealType.leftover_lunch else 1),
    )
    return [_meal_out(m, plan, recipes) for m in ordered]


def _plan_out(db: Session, plan: WeekPlan) -> WeekPlanOut:
    constraints = plan.constraints or {}
    prev_start = db.scalar(
        select(WeekPlan.start_date)
        .where(WeekPlan.start_date < plan.start_date)
        .order_by(WeekPlan.start_date.desc())
        .limit(1)
    )
    next_start = db.scalar(
        select(WeekPlan.start_date)
        .where(WeekPlan.start_date > plan.start_date)
        .order_by(WeekPlan.start_date)
        .limit(1)
    )
    return WeekPlanOut(
        id=plan.id,
        start_date=plan.start_date,
        end_date=plan.end_date,
        variety_score=float(plan.variety_score) if plan.variety_score is not None else None,
        variety_justification=constraints.get("variety_justification"),
        orientation=constraints.get("orientation"),
        meals=_load_plan_meals(db, plan),
        prev_start=prev_start,
        next_start=next_start,
    )


# ── Consultation ─────────────────────────────────────────────────────────────


@router.get("/plans", response_model=WeekPlanOut)
def get_plan(start: dt.date | None = None, db: Session = Depends(get_db)):
    """La semaine commençant `start` (lundi) — défaut : la semaine courante."""
    if start is None:
        today = dt.date.today()
        start = today - dt.timedelta(days=today.weekday())
    if start.weekday() != 0:
        raise HTTPException(422, f"{start} n'est pas un lundi")
    plan = db.scalar(select(WeekPlan).where(WeekPlan.start_date == start))
    if plan is None:
        # 404 « riche » : le front affiche l'état vide mais peut naviguer.
        prev_start = db.scalar(
            select(WeekPlan.start_date)
            .where(WeekPlan.start_date < start)
            .order_by(WeekPlan.start_date.desc())
            .limit(1)
        )
        next_start = db.scalar(
            select(WeekPlan.start_date)
            .where(WeekPlan.start_date > start)
            .order_by(WeekPlan.start_date)
            .limit(1)
        )
        raise HTTPException(
            404,
            detail={
                "message": "Pas de semaine générée pour cette date",
                "start_date": start.isoformat(),
                "prev_start": prev_start.isoformat() if prev_start else None,
                "next_start": next_start.isoformat() if next_start else None,
            },
        )
    return _plan_out(db, plan)


# ── Génération ───────────────────────────────────────────────────────────────


class GeneratePlanIn(BaseModel):
    start_date: dt.date | None = None  # défaut : lundi de la semaine suivante
    orientation: str | None = Field(default=None, max_length=500)
    force: bool = False  # régénère une semaine déjà générée


class GeneratePlanOut(BaseModel):
    job_id: int
    start_date: dt.date


@router.post("/plans/generate", response_model=GeneratePlanOut, status_code=202)
def generate_plan(payload: GeneratePlanIn | None = None):
    """Même moteur que le cron hebdo, en job de fond. Suivi via /api/admin/jobs."""
    payload = payload or GeneratePlanIn()
    start = payload.start_date or next_monday()
    if start.weekday() != 0:
        raise HTTPException(422, f"{start} n'est pas un lundi")
    job = enqueue_week_plan(start_date=start, orientation=payload.orientation, force=payload.force)
    return GeneratePlanOut(job_id=job.id, start_date=start)


# ── Retouches ────────────────────────────────────────────────────────────────


def _load_meal(db: Session, meal_id: int) -> tuple[PlannedMeal, WeekPlan]:
    meal = db.get(PlannedMeal, meal_id)
    if meal is None:
        raise HTTPException(404, "Repas introuvable")
    plan = db.get(WeekPlan, meal.plan_id)
    assert plan is not None  # FK garantie
    return meal, plan


def _meal_response(db: Session, meal: PlannedMeal, plan: WeekPlan) -> MealOut:
    recipes: dict[int, Recipe] = {}
    if meal.recipe_id:
        r = db.scalar(
            select(Recipe)
            .where(Recipe.id == meal.recipe_id)
            .options(selectinload(Recipe.photos), selectinload(Recipe.tags))
        )
        if r is not None:
            recipes[r.id] = r
    return _meal_out(meal, plan, recipes)


def _sync_dedicated_lunch(db: Session, plan: WeekPlan, dinner: PlannedMeal) -> None:
    """Recale la stratégie restes d'un dîner sur son plat : batch_friendly → cuisiné
    en double, le midi J+1 mange les restes (aucune ligne à part) ; sinon il faut un
    tup dédié à J+1 — ligne créée sans recette, que le front propose de choisir."""
    recipe = db.get(Recipe, dinner.recipe_id) if dinner.recipe_id else None
    batch = recipe is not None and recipe.batch_friendly
    dinner.leftover_role = LeftoverRole.makes_leftovers if batch else None
    lunch = db.scalar(
        select(PlannedMeal).where(
            PlannedMeal.plan_id == plan.id,
            PlannedMeal.source_meal_id == dinner.id,
            PlannedMeal.meal_type == MealType.leftover_lunch,
        )
    )
    if batch:
        if lunch is not None:
            db.delete(lunch)  # le midi J+1 mange les restes, la ligne tup tombe
    elif lunch is None and dinner.day != WeekDay.sunday:
        db.add(
            PlannedMeal(
                plan_id=plan.id,
                day=WeekDay(list(DAY_INDEX)[DAY_INDEX[dinner.day.value] + 1]),
                meal_type=MealType.leftover_lunch,
                leftover_role=LeftoverRole.dedicated_lunch,
                recipe_id=None,  # tup à choisir — le front propose ✏️ Modifier
                source_meal_id=dinner.id,
            )
        )


@router.get("/plans/meals/{meal_id}/suggestions", response_model=list[PlanRecipe])
def meal_suggestions(meal_id: int, db: Session = Depends(get_db)):
    """Les 4 plats présélectionnés du picker « ✏️ Modifier » — sélection CODE,
    sans LLM (mêmes règles que le préfiltre + anti-gaspi + fraîcheur), le
    « Voir plus » de la popin couvrant le choix manuel dans la bibliothèque."""
    meal, plan = _load_meal(db, meal_id)
    pool = (
        dinner_pool(db, start_date=plan.start_date)
        if meal.meal_type == MealType.dinner
        else lunch_pool(db)
    )
    used = set(
        db.scalars(
            select(PlannedMeal.recipe_id).where(
                PlannedMeal.plan_id == plan.id, PlannedMeal.recipe_id.is_not(None)
            )
        )
    )
    candidates = [r for r in pool if r.id not in used]
    inventory_labels = list(
        db.scalars(select(InventoryItem.label).where(InventoryItem.available.is_(True)))
    )
    last = last_cooked_map(db)
    far_past = dt.date(1970, 1, 1)
    candidates.sort(
        key=lambda r: (
            -len(inventory_matches(r, inventory_labels)),
            last.get(r.id, far_past),
            r.id,
        )
    )
    return [_plan_recipe(r) for r in candidates[:4]]


class ChangeMealIn(BaseModel):
    recipe_id: int


@router.patch("/plans/meals/{meal_id}", response_model=MealOut)
def change_meal(meal_id: int, payload: ChangeMealIn, db: Session = Depends(get_db)):
    """Change le plat d'un repas (picker ✏️ ou 🍲 Planifier sur un soir libéré).
    Pour un dîner, recale le déjeuner du lendemain : tup dédié créé, conservé ou
    supprimé selon `batch_friendly` du nouveau plat. Indisponible au passé."""
    meal, plan = _load_meal(db, meal_id)
    if meal_date(plan.start_date, meal.day) < dt.date.today():
        raise HTTPException(409, "Les jours passés ne se modifient plus")

    recipe = db.get(Recipe, payload.recipe_id)
    if recipe is None or recipe.status != RecipeStatus.approved:
        raise HTTPException(422, "Recette introuvable ou non approuvée")
    allowed = (
        (DishType.main,) if meal.meal_type == MealType.dinner else (DishType.main, DishType.starter)
    )
    if recipe.dish_type not in allowed:
        raise HTTPException(
            422, f"Un {meal.meal_type.value} ne peut pas être un {recipe.dish_type.value}"
        )

    meal.recipe_id = recipe.id
    meal.freed = False
    meal.freed_reason = None
    meal.comment = None

    if meal.meal_type == MealType.dinner:
        _sync_dedicated_lunch(db, plan, meal)
    db.commit()
    return _meal_response(db, meal, plan)


class SwapMealsIn(BaseModel):
    with_meal_id: int


@router.post("/plans/meals/{meal_id}/swap", response_model=WeekPlanOut)
def swap_meals(meal_id: int, payload: SwapMealsIn, db: Session = Depends(get_db)):
    """⇄ Échange les menus de deux jours de la même semaine : le plat, son état
    « libéré » et l'argument du moteur suivent le jour d'arrivée, et les tups des
    deux jours se recalent. Autorisé sur un jour passé — contrairement à ✏️
    Modifier : la semaine doit pouvoir refléter ce qu'on a vraiment mangé.
    Renvoie la semaine entière, l'échange touchant jusqu'à quatre lignes."""
    meal, plan = _load_meal(db, meal_id)
    other, other_plan = _load_meal(db, payload.with_meal_id)
    if other.id == meal.id:
        raise HTTPException(422, "Il faut deux jours différents")
    if other_plan.id != plan.id:
        raise HTTPException(422, "Les deux repas doivent appartenir à la même semaine")
    if meal.meal_type != MealType.dinner or other.meal_type != MealType.dinner:
        raise HTTPException(422, "Seuls les dîners s'échangent")

    menu = ("recipe_id", "freed", "freed_reason", "comment")
    snapshot = {field: getattr(meal, field) for field in menu}
    for field in menu:
        setattr(meal, field, getattr(other, field))
        setattr(other, field, snapshot[field])

    # L'argument du moteur est indexé par jour : il suit son plat. Réassignation
    # (et non mutation) — la colonne JSONB n'est pas suivie en place.
    constraints = plan.constraints or {}
    whys = dict(constraints.get("dinners") or {})
    if whys:
        whys[meal.day.value], whys[other.day.value] = (
            whys.get(other.day.value),
            whys.get(meal.day.value),
        )
        plan.constraints = {**constraints, "dinners": whys}

    for dinner in (meal, other):
        _sync_dedicated_lunch(db, plan, dinner)
    db.commit()
    return _plan_out(db, plan)


class FreeMealIn(BaseModel):
    reason: FreedReason | None = None  # au choix, optionnel (maquette)
    comment: str | None = Field(default=None, max_length=240)


@router.post("/plans/meals/{meal_id}/free", response_model=MealOut)
def free_meal(meal_id: int, payload: FreeMealIn | None = None, db: Session = Depends(get_db)):
    """Libère un soir (ou marque un repas passé « non réalisé »). Réversible —
    la recette reste en place, seul le flag `freed` change."""
    meal, plan = _load_meal(db, meal_id)
    payload = payload or FreeMealIn()
    meal.freed = True
    meal.freed_reason = payload.reason
    meal.comment = (payload.comment or "").strip() or None
    db.commit()
    return _meal_response(db, meal, plan)


@router.post("/plans/meals/{meal_id}/unfree", response_model=MealOut)
def unfree_meal(meal_id: int, db: Session = Depends(get_db)):
    """↺ Rétablir : annule la libération, le repas reprend sa recette."""
    meal, plan = _load_meal(db, meal_id)
    meal.freed = False
    meal.freed_reason = None
    meal.comment = None
    db.commit()
    return _meal_response(db, meal, plan)
