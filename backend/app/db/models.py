"""Les 25 tables du MLD (docs/13-mld.md) — identifiants anglais, libellés français en base.

Choix d'implémentation notables :
- `household_equipment.active` : le MLD définit la jonction « appareil possédé » ;
  le toggle actif/inactif de l'écran Profils (docs/01) exige un flag persistant —
  colonne additive documentée dans le MLD.
- Enums PostgreSQL natifs, nommés `<table>_<colonne>` pour la stabilité Alembic.
"""

from __future__ import annotations

import datetime as dt
import enum

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def pk() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def penum(e: type[enum.Enum], name: str, **kw) -> SAEnum:
    return SAEnum(e, name=name, values_callable=lambda x: [m.value for m in x], **kw)


# ── Enums ────────────────────────────────────────────────────────────────────


class Diet(enum.StrEnum):
    omnivore = "omnivore"
    flexitarian = "flexitarian"
    vegetarian = "vegetarian"
    vegan = "vegan"
    pescatarian = "pescatarian"


class Appetite(enum.StrEnum):
    small = "small"
    normal = "normal"
    large = "large"


class InventoryLocation(enum.StrEnum):
    fresh = "fresh"
    pantry = "pantry"


class DishType(enum.StrEnum):
    main = "main"
    starter = "starter"
    apero = "apero"
    dessert = "dessert"
    cake = "cake"


class Difficulty(enum.StrEnum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class RecipeOrigin(enum.StrEnum):
    paper = "paper"
    brief = "brief"
    ai_suggested = "ai_suggested"
    manual = "manual"


class RecipeStatus(enum.StrEnum):
    proposed = "proposed"
    in_review = "in_review"
    approved = "approved"
    rejected = "rejected"
    archived = "archived"


class HouseholdVerdict(enum.StrEnum):
    to_try = "to_try"
    liked = "liked"
    disliked = "disliked"


class Unit(enum.StrEnum):
    g = "g"
    kg = "kg"
    ml = "ml"
    cl = "cl"
    l = "l"  # noqa: E741
    piece = "piece"
    tsp = "tsp"
    tbsp = "tbsp"
    pinch = "pinch"
    clove = "clove"
    bunch = "bunch"
    packet = "packet"
    slice = "slice"
    glass = "glass"
    none = "none"


class TipOrigin(enum.StrEnum):
    source = "source"
    household = "household"


class EquipmentType(enum.StrEnum):
    food_processor = "food_processor"
    yogurt_maker = "yogurt_maker"
    oven = "oven"
    stovetop = "stovetop"
    other = "other"


class CriterionType(enum.StrEnum):
    flag = "flag"
    score = "score"


class CriterionDomain(enum.StrEnum):
    nutrition = "nutrition"
    practical = "practical"
    cost = "cost"


class AdaptationScope(enum.StrEnum):
    member = "member"
    household = "household"


class Suitability(enum.StrEnum):
    ok = "ok"
    adaptable = "adaptable"
    not_ok = "not_ok"


class WeekDay(enum.StrEnum):
    monday = "monday"
    tuesday = "tuesday"
    wednesday = "wednesday"
    thursday = "thursday"
    friday = "friday"
    saturday = "saturday"
    sunday = "sunday"


class MealType(enum.StrEnum):
    dinner = "dinner"
    leftover_lunch = "leftover_lunch"


class LeftoverRole(enum.StrEnum):
    makes_leftovers = "makes_leftovers"
    eats_leftovers = "eats_leftovers"
    dedicated_lunch = "dedicated_lunch"


class FreedReason(enum.StrEnum):
    leftovers = "leftovers"
    fast_food = "fast_food"
    restaurant = "restaurant"
    other_recipe = "other_recipe"


class AiFunction(enum.StrEnum):
    extraction = "extraction"
    rating = "rating"
    adaptation = "adaptation"
    proposal = "proposal"
    week_plan = "week_plan"
    embedding = "embedding"


# ── Foyer et profils ─────────────────────────────────────────────────────────


class Household(Base):
    __tablename__ = "household"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120))
    target_budget: Mapped[float | None] = mapped_column(Numeric(8, 2))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    members: Mapped[list[HouseholdMember]] = relationship(back_populates="household")


class HouseholdMember(Base):
    __tablename__ = "household_member"

    id: Mapped[int] = pk()
    household_id: Mapped[int] = mapped_column(ForeignKey("household.id"))
    name: Mapped[str] = mapped_column(String(80))
    diet: Mapped[Diet] = mapped_column(penum(Diet, "household_member_diet"), default=Diet.omnivore)
    appetite: Mapped[Appetite] = mapped_column(
        penum(Appetite, "household_member_appetite"), default=Appetite.normal
    )
    free_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    household: Mapped[Household] = relationship(back_populates="members")
    states: Mapped[list[MemberState]] = relationship(
        back_populates="member", cascade="all, delete-orphan"
    )
    goals: Mapped[list[MemberGoal]] = relationship(
        back_populates="member", cascade="all, delete-orphan"
    )


class InventoryItem(Base):
    __tablename__ = "inventory_item"

    id: Mapped[int] = pk()
    household_id: Mapped[int] = mapped_column(ForeignKey("household.id"))
    label: Mapped[str] = mapped_column(String(120))
    location: Mapped[InventoryLocation] = mapped_column(
        penum(InventoryLocation, "inventory_item_location"), default=InventoryLocation.fresh
    )
    available: Mapped[bool] = mapped_column(Boolean, default=True)


class MemberGoal(Base):
    __tablename__ = "member_goal"

    id: Mapped[int] = pk()
    member_id: Mapped[int] = mapped_column(ForeignKey("household_member.id"))
    goal_id: Mapped[int] = mapped_column(ForeignKey("health_goal.id"))

    member: Mapped[HouseholdMember] = relationship(back_populates="goals")
    goal: Mapped[HealthGoal] = relationship()


class MemberState(Base):
    __tablename__ = "member_state"

    id: Mapped[int] = pk()
    member_id: Mapped[int] = mapped_column(ForeignKey("household_member.id"))
    state_id: Mapped[int] = mapped_column(ForeignKey("state.id"))

    member: Mapped[HouseholdMember] = relationship(back_populates="states")
    state: Mapped[State] = relationship()


class HouseholdEquipment(Base):
    __tablename__ = "household_equipment"

    id: Mapped[int] = pk()
    household_id: Mapped[int] = mapped_column(ForeignKey("household.id"))
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    equipment: Mapped[Equipment] = relationship()


# ── Recettes ─────────────────────────────────────────────────────────────────


class Recipe(Base):
    __tablename__ = "recipe"

    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    dish_type: Mapped[DishType] = mapped_column(penum(DishType, "recipe_dish_type"))
    base_servings: Mapped[int | None] = mapped_column(SmallInteger)
    prep_time_min: Mapped[int | None] = mapped_column(SmallInteger)
    cook_time_min: Mapped[int | None] = mapped_column(SmallInteger)
    difficulty: Mapped[Difficulty | None] = mapped_column(penum(Difficulty, "recipe_difficulty"))
    origin: Mapped[RecipeOrigin] = mapped_column(penum(RecipeOrigin, "recipe_origin"))
    status: Mapped[RecipeStatus] = mapped_column(
        penum(RecipeStatus, "recipe_status"), default=RecipeStatus.proposed
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    batch_friendly: Mapped[bool] = mapped_column(Boolean, default=False)
    household_verdict: Mapped[HouseholdVerdict] = mapped_column(
        penum(HouseholdVerdict, "recipe_household_verdict"), default=HouseholdVerdict.to_try
    )
    source_scan_id: Mapped[int | None] = mapped_column(ForeignKey("source_scan.id"))
    page_start: Mapped[int | None] = mapped_column(SmallInteger)
    page_end: Mapped[int | None] = mapped_column(SmallInteger)
    # Anti-doublon des propositions (session 3) : vecteur sans dimension figée —
    # le modèle d'embedding est un alias LiteLLM interchangeable, et à l'échelle
    # d'un foyer le scan exact suffit (pas d'index pgvector).
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    # Métadonnées d'une candidate IA (why / suitable_for / caveats), affichées
    # dans Idées tant que la recette est `proposed`.
    proposal_meta: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(80))

    ingredients: Mapped[list[RecipeIngredient]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan", order_by="RecipeIngredient.id"
    )
    steps: Mapped[list[RecipeStep]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan", order_by="RecipeStep.position"
    )
    tips: Mapped[list[Tip]] = relationship(back_populates="recipe", cascade="all, delete-orphan")
    photos: Mapped[list[RecipePhoto]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan"
    )
    equipments: Mapped[list[RecipeEquipment]] = relationship(cascade="all, delete-orphan")
    tags: Mapped[list[RecipeTag]] = relationship(cascade="all, delete-orphan")
    adaptations: Mapped[list[Adaptation]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan"
    )
    source_scan: Mapped[SourceScan | None] = relationship()


class Ingredient(Base):
    __tablename__ = "ingredient"

    id: Mapped[int] = pk()
    canonical_name: Mapped[str] = mapped_column(String(160), unique=True)
    category: Mapped[str | None] = mapped_column(String(80))


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredient"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredient.id"))
    original_label: Mapped[str] = mapped_column(String(240))
    quantity: Mapped[float | None] = mapped_column(Numeric(10, 2))
    unit: Mapped[Unit] = mapped_column(penum(Unit, "recipe_ingredient_unit"), default=Unit.none)
    optional: Mapped[bool] = mapped_column(Boolean, default=False)
    group_label: Mapped[str | None] = mapped_column(String(80))

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    ingredient: Mapped[Ingredient] = relationship()


class RecipeStep(Base):
    __tablename__ = "recipe_step"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    position: Mapped[int] = mapped_column(SmallInteger)
    instruction: Mapped[str] = mapped_column(Text)
    duration_min: Mapped[int | None] = mapped_column(SmallInteger)
    technique: Mapped[str | None] = mapped_column(String(80))
    safety_alert: Mapped[str | None] = mapped_column(Text)

    recipe: Mapped[Recipe] = relationship(back_populates="steps")


class Tip(Base):
    __tablename__ = "tip"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    content: Mapped[str] = mapped_column(Text)
    origin: Mapped[TipOrigin] = mapped_column(penum(TipOrigin, "tip_origin"))
    added_on: Mapped[dt.date | None] = mapped_column(Date)

    recipe: Mapped[Recipe] = relationship(back_populates="tips")


class RecipePhoto(Base):
    __tablename__ = "recipe_photo"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    url: Mapped[str] = mapped_column(String(500))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    caption: Mapped[str | None] = mapped_column(String(200))
    origin: Mapped[TipOrigin] = mapped_column(
        penum(TipOrigin, "recipe_photo_origin"), default=TipOrigin.household
    )
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    recipe: Mapped[Recipe] = relationship(back_populates="photos")


class SourceScan(Base):
    __tablename__ = "source_scan"

    id: Mapped[int] = pk()
    drive_file_id: Mapped[str] = mapped_column(String(120))
    drive_url: Mapped[str] = mapped_column(String(500))
    page_count: Mapped[int] = mapped_column(SmallInteger)
    hash: Mapped[str | None] = mapped_column(String(64))
    imported_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), unique=True)
    type: Mapped[EquipmentType] = mapped_column(penum(EquipmentType, "equipment_type"))


class RecipeEquipment(Base):
    __tablename__ = "recipe_equipment"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"))

    equipment: Mapped[Equipment] = relationship()


class Tag(Base):
    __tablename__ = "tag"

    id: Mapped[int] = pk()
    label: Mapped[str] = mapped_column(String(60), unique=True)


class RecipeTag(Base):
    __tablename__ = "recipe_tag"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"))

    tag: Mapped[Tag] = relationship()


# ── Notation ─────────────────────────────────────────────────────────────────


class RatingCriterion(Base):
    __tablename__ = "rating_criterion"

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(String(60), unique=True)
    label: Mapped[str] = mapped_column(String(120))
    type: Mapped[CriterionType] = mapped_column(penum(CriterionType, "rating_criterion_type"))
    scale: Mapped[str] = mapped_column(String(40))
    domain: Mapped[CriterionDomain] = mapped_column(
        penum(CriterionDomain, "rating_criterion_domain")
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Rating(Base):
    __tablename__ = "rating"
    __table_args__ = (
        UniqueConstraint("recipe_id", "criterion_id", name="uq_rating_recipe_criterion"),
    )

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("rating_criterion.id"))
    value: Mapped[str] = mapped_column(String(40))
    justification: Mapped[str | None] = mapped_column(Text)

    criterion: Mapped[RatingCriterion] = relationship()


# ── Adaptation ───────────────────────────────────────────────────────────────


class Adaptation(Base):
    __tablename__ = "adaptation"

    id: Mapped[int] = pk()
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id"))
    scope: Mapped[AdaptationScope] = mapped_column(penum(AdaptationScope, "adaptation_scope"))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("household_member.id"))
    substitutions: Mapped[list] = mapped_column(JSONB, default=list)
    modified_steps: Mapped[list | None] = mapped_column(JSONB)
    warnings: Mapped[list | None] = mapped_column(JSONB)
    nutrition_values: Mapped[dict | None] = mapped_column(JSONB)
    suitability: Mapped[Suitability] = mapped_column(penum(Suitability, "adaptation_suitability"))
    justification: Mapped[str | None] = mapped_column(Text)

    recipe: Mapped[Recipe] = relationship(back_populates="adaptations")
    member: Mapped[HouseholdMember | None] = relationship()


# ── Planning ─────────────────────────────────────────────────────────────────


class WeekPlan(Base):
    __tablename__ = "week_plan"

    id: Mapped[int] = pk()
    household_id: Mapped[int] = mapped_column(ForeignKey("household.id"))
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    constraints: Mapped[dict | None] = mapped_column(JSONB)
    variety_score: Mapped[float | None] = mapped_column(Numeric(4, 3))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PlannedMeal(Base):
    __tablename__ = "planned_meal"

    id: Mapped[int] = pk()
    plan_id: Mapped[int] = mapped_column(ForeignKey("week_plan.id"))
    day: Mapped[WeekDay] = mapped_column(penum(WeekDay, "planned_meal_day"))
    meal_type: Mapped[MealType] = mapped_column(
        penum(MealType, "planned_meal_meal_type"), default=MealType.dinner
    )
    leftover_role: Mapped[LeftoverRole | None] = mapped_column(
        penum(LeftoverRole, "planned_meal_leftover_role")
    )
    recipe_id: Mapped[int | None] = mapped_column(ForeignKey("recipe.id"))
    source_meal_id: Mapped[int | None] = mapped_column(ForeignKey("planned_meal.id"))
    freed: Mapped[bool] = mapped_column(Boolean, default=False)
    freed_reason: Mapped[FreedReason | None] = mapped_column(
        penum(FreedReason, "planned_meal_freed_reason")
    )
    comment: Mapped[str | None] = mapped_column(String(240))


# ── Nomenclatures ────────────────────────────────────────────────────────────


class HealthGoal(Base):
    __tablename__ = "health_goal"

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(String(60), unique=True)
    label: Mapped[str] = mapped_column(String(120))


class State(Base):
    __tablename__ = "state"

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(String(60), unique=True)
    label: Mapped[str] = mapped_column(String(120))


# ── Audit IA ─────────────────────────────────────────────────────────────────


class AiCallLog(Base):
    __tablename__ = "ai_call_log"

    id: Mapped[int] = pk()
    function: Mapped[AiFunction] = mapped_column(penum(AiFunction, "ai_call_log_function"))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    input: Mapped[dict] = mapped_column(JSONB)
    output: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
