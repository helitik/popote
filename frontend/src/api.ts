/** Petit client fetch typé pour l'API Popote (base `/api`). */

import type {
  AdaptResolution,
  BriefCreateResult,
  DishType,
  GenerateIdeasResult,
  HouseholdVerdict,
  Household,
  HouseholdEquipment,
  IdeaCard,
  Job,
  InventoryItem,
  InventoryLocation,
  Member,
  MemberInput,
  Nomenclatures,
  Photo,
  RecipeCard,
  RecipeDetail,
  RecipeEditResult,
  RecipeListResponse,
  RecipeManualEdit,
  Tip,
} from './types';

const BASE = '/api';

type NetworkListener = (down: boolean) => void;
let networkListener: NetworkListener | null = null;

/** L'app s'abonne pour afficher/masquer le bandeau « API injoignable ». */
export function onNetworkChange(fn: NetworkListener): void {
  networkListener = fn;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, init);
  } catch (err) {
    networkListener?.(true);
    throw err;
  }
  networkListener?.(false);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      /* corps non JSON — on garde statusText */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

// ── Nomenclatures & foyer ────────────────────────────────────────────────────

export const getNomenclatures = () => request<Nomenclatures>('/nomenclatures');

export const getHousehold = () => request<Household>('/household');

// ── Inventaire (potager & stocks) ────────────────────────────────────────────

export const listInventory = () => request<InventoryItem[]>('/household/inventory');

export const addInventoryItem = (label: string, location: InventoryLocation) =>
  request<InventoryItem>('/household/inventory', json('POST', { label, location }));

export const patchInventoryItem = (id: number, patch: { available?: boolean; label?: string }) =>
  request<InventoryItem>(`/household/inventory/${id}`, json('PATCH', patch));

export const deleteInventoryItem = (id: number) =>
  request<void>(`/household/inventory/${id}`, { method: 'DELETE' });

// ── Appareils du foyer ───────────────────────────────────────────────────────

export const listEquipment = () => request<HouseholdEquipment[]>('/household/equipment');

export const addEquipment = (name: string) =>
  request<HouseholdEquipment>('/household/equipment', json('POST', { name }));

export const patchEquipment = (id: number, patch: { active?: boolean }) =>
  request<HouseholdEquipment>(`/household/equipment/${id}`, json('PATCH', patch));

export const deleteEquipment = (id: number) =>
  request<void>(`/household/equipment/${id}`, { method: 'DELETE' });

// ── Membres ──────────────────────────────────────────────────────────────────

export const listMembers = () => request<Member[]>('/members');

export const createMember = (input: Partial<MemberInput> & { name: string }) =>
  request<Member>('/members', json('POST', input));

export const updateMember = (id: number, input: MemberInput) =>
  request<Member>(`/members/${id}`, json('PUT', input));

export const deleteMember = (id: number) =>
  request<void>(`/members/${id}`, { method: 'DELETE' });

// ── Recettes ─────────────────────────────────────────────────────────────────

export interface RecipeListParams {
  dish_type?: DishType;
  equipment_id?: number;
  q?: string;
  page?: number;
  page_size?: number;
}

export function listRecipes(params: RecipeListParams): Promise<RecipeListResponse> {
  const search = new URLSearchParams();
  if (params.dish_type) search.set('dish_type', params.dish_type);
  if (params.equipment_id != null) search.set('equipment_id', String(params.equipment_id));
  if (params.q) search.set('q', params.q);
  if (params.page != null) search.set('page', String(params.page));
  if (params.page_size != null) search.set('page_size', String(params.page_size));
  const qs = search.toString();
  return request<RecipeListResponse>(`/recipes${qs ? `?${qs}` : ''}`);
}

export const getRecipe = (id: number) => request<RecipeDetail>(`/recipes/${id}`);

export const patchRecipe = (
  id: number,
  patch: { batch_friendly?: boolean; household_verdict?: HouseholdVerdict },
) => request<RecipeCard>(`/recipes/${id}`, json('PATCH', patch));

// ── Idées : propositions à trancher (briefs, puis candidates du cron) ────────

export const listIdeas = () => request<IdeaCard[]>('/ideas');

/** « ✨ Demander d'autres idées » : lance en fond une fournée de candidates IA
    (~4 fiches, ~2 min). Suivi via listJobs (kind=proposals). */
export const generateIdeas = (orientation?: string) =>
  request<GenerateIdeasResult>('/ideas/generate', json('POST', orientation ? { orientation } : {}));

/** Jobs in-process (pipeline recette, fournée d'idées…) — plus récents d'abord. */
export const listJobs = () => request<Job[]>('/admin/jobs');

/** proposed → approved : entre en bibliothèque, le pipeline notation +
    adaptations démarre en arrière-plan. */
export const approveRecipe = (id: number) =>
  request<RecipeCard>(`/recipes/${id}/approve`, json('POST', {}));

/** proposed → rejected, motif optionnel. Aucun appel LLM. */
export const rejectRecipe = (id: number, reason?: string) =>
  request<RecipeCard>(`/recipes/${id}/reject`, json('POST', reason ? { reason } : {}));

/** Résolution d'adaptation : qui mange + portions → recette adaptée & validée. */
export function adaptRecipe(
  id: number,
  memberIds: number[],
  servings: number,
): Promise<AdaptResolution> {
  const search = new URLSearchParams();
  for (const memberId of memberIds) search.append('member_ids', String(memberId));
  search.set('servings', String(servings));
  return request<AdaptResolution>(`/recipes/${id}/adapt?${search.toString()}`);
}

/** Création par brief : brief et/ou photo(s) d'appui → fiche `proposed` rédigée
    et titrée par le LLM (1-3 min), à approuver ensuite. */
export function createRecipeByBrief(brief: string, photos: File[]): Promise<BriefCreateResult> {
  const form = new FormData();
  if (brief) form.append('brief', brief);
  for (const photo of photos) form.append('photos', photo);
  return request<BriefCreateResult>('/recipes', { method: 'POST', body: form });
}

/** Modification de la fiche par consigne libre : le LLM régénère et re-note (1-3 min). */
export const editRecipeByPrompt = (id: number, prompt: string) =>
  request<RecipeEditResult>(`/recipes/${id}/edit`, json('POST', { prompt }));

/** Modification manuelle (formulaire) : la fiche est remplacée telle quelle, sans LLM.
    Sur une recette approuvée, notation + adaptations repartent en arrière-plan. */
export const updateRecipeManual = (id: number, payload: RecipeManualEdit) =>
  request<RecipeEditResult>(`/recipes/${id}`, json('PUT', payload));

export function uploadRecipePhoto(recipeId: number, file: File, caption?: string): Promise<Photo> {
  const form = new FormData();
  form.append('file', file);
  if (caption) form.append('caption', caption);
  return request<Photo>(`/recipes/${recipeId}/photos`, { method: 'POST', body: form });
}

export const deleteRecipePhoto = (recipeId: number, photoId: number) =>
  request<void>(`/recipes/${recipeId}/photos/${photoId}`, { method: 'DELETE' });

export const addRecipeTip = (recipeId: number, content: string) =>
  request<Tip>(`/recipes/${recipeId}/tips`, json('POST', { content }));

export const deleteRecipeTip = (recipeId: number, tipId: number) =>
  request<void>(`/recipes/${recipeId}/tips/${tipId}`, { method: 'DELETE' });
