/** Types de l'API Popote (backend FastAPI, base `/api`). */

// ── Nomenclatures ────────────────────────────────────────────────────────────

export interface NomenclatureItem {
  id: number;
  key: string;
  label: string;
}

export interface EquipmentCatalogItem {
  id: number;
  name: string;
  type: string;
}

export interface RatingCriterion {
  id: number;
  key: string;
  label: string;
  type: string;
  scale: string;
  domain: string;
  active: boolean;
}

export interface Nomenclatures {
  states: NomenclatureItem[];
  health_goals: NomenclatureItem[];
  equipment_catalog: EquipmentCatalogItem[];
  rating_criteria: RatingCriterion[];
}

// ── Foyer ────────────────────────────────────────────────────────────────────

export interface Household {
  id: number;
  name: string;
  target_budget: number | null;
}

export type InventoryLocation = 'fresh' | 'pantry';

export interface InventoryItem {
  id: number;
  label: string;
  location: InventoryLocation;
  available: boolean;
}

export interface HouseholdEquipment {
  id: number;
  equipment_id: number;
  name: string;
  type: string;
  active: boolean;
}

// ── Membres ──────────────────────────────────────────────────────────────────

export type Diet = 'omnivore' | 'flexitarian' | 'vegetarian' | 'vegan' | 'pescatarian';
export type Appetite = 'small' | 'normal' | 'large';

export interface Member {
  id: number;
  name: string;
  diet: Diet;
  appetite: Appetite;
  free_notes: string | null;
  state_ids: number[];
  goal_ids: number[];
}

export interface MemberInput {
  name: string;
  diet: Diet;
  appetite: Appetite;
  free_notes: string | null;
  state_ids: number[];
  goal_ids: number[];
}

// ── Recettes ─────────────────────────────────────────────────────────────────

export type DishType = 'main' | 'starter' | 'apero' | 'dessert' | 'cake';
export type Suitability = 'ok' | 'adaptable' | 'not_ok';

export interface RecipeBadge {
  member_id: number | null;
  scope: string;
  suitability: Suitability;
  justification: string | null;
}

export interface RecipeCard {
  id: number;
  title: string;
  dish_type: DishType;
  prep_time_min: number | null;
  cook_time_min: number | null;
  base_servings: number | null;
  status: string;
  origin: string;
  batch_friendly: boolean;
  household_verdict: string;
  photo_url: string | null;
  tags: string[];
  badges: RecipeBadge[];
  equilibre: string | null;
}

export interface RecipeListResponse {
  items: RecipeCard[];
  total: number;
  page: number;
  pages: number;
  counts_by_type: Partial<Record<DishType, number>>;
  total_all: number;
}

export interface Ingredient {
  id: number;
  original_label: string;
  canonical_name: string;
  quantity: number | null;
  unit: string;
  optional: boolean;
  group_label: string | null;
}

export interface Step {
  id: number;
  position: number;
  instruction: string;
  duration_min: number | null;
  technique: string | null;
  safety_alert: string | null;
}

export interface Tip {
  id: number;
  content: string;
  origin: string;
  added_on: string | null;
}

export interface Photo {
  id: number;
  url: string;
  is_primary: boolean;
  caption: string | null;
  origin: string;
}

export interface Rating {
  criterion_key: string;
  criterion_label: string;
  scale: string;
  domain: string;
  value: string;
  justification: string | null;
}

// ── Adaptation (GET /recipes/{id}/adapt) ─────────────────────────────────────

export type SuitabilityOrUnknown = Suitability | 'unknown';
export type SubstitutionCategory = 'safety' | 'nutrition' | 'taste' | 'availability';
export type HouseholdVerdict = 'liked' | 'disliked' | 'to_try';

export interface AdaptRefusal {
  member_id: number;
  name: string;
  suitability: Suitability;
  justification: string | null;
}

export interface AdaptMemberVerdict {
  member_id: number;
  name: string;
  suitability: SuitabilityOrUnknown;
  justification: string | null;
}

export interface AdaptSubstitution {
  from_label: string | null;
  to_label: string;
  reason: string;
  category: SubstitutionCategory;
  sources: string[];
  ingredient_id: number | null;
}

export interface AdaptIngredient {
  id: number;
  original_label: string;
  canonical_name: string;
  quantity: number | null;
  unit: string;
  optional: boolean;
  group_label: string | null;
  substitution: AdaptSubstitution | null;
}

export interface AdaptStep {
  position: number;
  instruction: string;
  duration_min: number | null;
  safety_alert: string | null;
  modified: boolean;
  modified_for: string[];
}

export interface AdaptResolution {
  recipe_id: number;
  title: string;
  base_servings: number | null;
  servings: number;
  factor: number;
  ok: boolean;
  refusals: AdaptRefusal[];
  member_verdicts: AdaptMemberVerdict[];
  household_suitability: Suitability | null;
  substitutions: AdaptSubstitution[];
  ingredients: AdaptIngredient[];
  steps: AdaptStep[];
  warnings: string[];
  missing_members: number[];
  tips: string[];
}

/** Réponse de POST /recipes (création par brief, LLM) — fiche `proposed`. */
export interface BriefCreateResult {
  id: number;
  title: string;
  dish_type: DishType;
  ingredient_count: number;
  uncertain_fields: string[];
  photo_analyzed: boolean;
  pipeline_job_id: number | null;
}

/** Réponse de POST /recipes/{id}/edit (fiche régénérée par prompt).
    `pipeline_job_id` est nul sur une fiche encore proposée (pipeline différé). */
export interface RecipeEditResult {
  id: number;
  title: string;
  uncertain_fields: string[];
  pipeline_job_id: number | null;
}

// ── Modification manuelle (PUT /recipes/{id}, formulaire sans LLM) ───────────

export interface ManualIngredient {
  original_label: string;
  canonical_name: string;
  quantity: number | null;
  unit: string;
  optional: boolean;
  group_label: string | null;
}

export interface ManualStep {
  position: number;
  instruction: string;
  duration_min: number | null;
  technique: string | null;
  safety_alert: string | null;
}

/** Fiche complète envoyée par le formulaire manuel — remplace l'existante. */
export interface RecipeManualEdit {
  title: string;
  description: string | null;
  dish_type: DishType;
  base_servings: number | null;
  prep_time_min: number | null;
  cook_time_min: number | null;
  difficulty: string | null;
  batch_friendly: boolean;
  equipments: string[];
  ingredients: ManualIngredient[];
  steps: ManualStep[];
  tags: string[];
}

/** Recette `proposed` en attente de décision (onglet Idées).
    `why` / `suitable_for` / `caveats` ne sont renseignés que pour les
    candidates IA (`origin=ai_suggested`, cron ou demande à la main). */
export interface IdeaCard {
  id: number;
  title: string;
  dish_type: DishType;
  origin: string;
  created_at: string;
  why: string | null;
  suitable_for: number[];
  caveats: string[];
}

/** Réponse de POST /ideas/generate — fournée de candidates en job de fond. */
export interface GenerateIdeasResult {
  job_id: number;
}

/** Réponse de POST /plans/generate — planification d'une semaine en job de fond. */
export interface GeneratePlanResult {
  job_id: number;
  start_date: string; // lundi ISO effectivement planifié
}

// ── Jobs de fond (GET /admin/jobs) ───────────────────────────────────────────

export type JobStatus = 'queued' | 'running' | 'done' | 'failed';

export interface Job {
  id: number;
  kind: string;
  label: string;
  recipe_id: number | null;
  status: JobStatus;
  done: number;
  total: number;
  errors: string[];
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

// ── Planning de semaine (GET /plans) ─────────────────────────────────────────

export type WeekDayName =
  | 'monday'
  | 'tuesday'
  | 'wednesday'
  | 'thursday'
  | 'friday'
  | 'saturday'
  | 'sunday';

export type PlanMealType = 'dinner' | 'leftover_lunch';
export type LeftoverRole = 'makes_leftovers' | 'eats_leftovers' | 'dedicated_lunch';
export type FreedReason = 'leftovers' | 'fast_food' | 'restaurant' | 'other_recipe';

/** Recette telle que vue par le planning (carte réduite). */
export interface PlanRecipe {
  id: number;
  title: string;
  dish_type: DishType;
  batch_friendly: boolean;
  household_verdict: string;
  total_time_min: number | null;
  photo_url: string | null;
  tags: string[];
}

export interface MealOut {
  id: number;
  day: WeekDayName;
  date: string; // YYYY-MM-DD
  meal_type: PlanMealType;
  leftover_role: LeftoverRole | null;
  freed: boolean;
  freed_reason: FreedReason | null;
  comment: string | null;
  source_meal_id: number | null;
  why: string | null;
  /** Nulle sur un tup « à choisir » (créé après un changement de dîner). */
  recipe: PlanRecipe | null;
}

export interface WeekPlanOut {
  id: number;
  start_date: string; // lundi, YYYY-MM-DD
  end_date: string;
  variety_score: number | null; // 0–1
  variety_justification: string | null;
  orientation: string | null;
  prev_start: string | null; // navigation ← historique
  next_start: string | null; // navigation → semaine prévue
  /** Trié chronologiquement : pour un même jour, le midi (tup) avant le dîner. */
  meals: MealOut[];
}

/** `detail` du 404 « riche » de GET /plans — l'état vide reste navigable. */
export interface PlanMissingDetail {
  message: string;
  start_date: string;
  prev_start: string | null;
  next_start: string | null;
}

export interface RecipeDetail extends RecipeCard {
  description: string | null;
  difficulty: string | null;
  rejection_reason: string | null;
  ingredients: Ingredient[];
  steps: Step[];
  tips: Tip[];
  photos: Photo[];
  equipments: string[];
  ratings: Rating[];
}
