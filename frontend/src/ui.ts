/** Libellés & aides visuelles partagés (mêmes conventions que la maquette). */

import type { Appetite, Diet, DishType, Suitability } from './types';

// ── Types de plat ────────────────────────────────────────────────────────────

export const DISH_TYPES: Record<DishType, { label: string; single: string; icon: string }> = {
  main: { label: 'Plats', single: 'Plat', icon: '🍽' },
  starter: { label: 'Entrées', single: 'Entrée', icon: '🥗' },
  dessert: { label: 'Desserts', single: 'Dessert', icon: '🍮' },
  cake: { label: 'Gâteaux', single: 'Gâteau', icon: '🧁' },
  apero: { label: 'Apéros', single: 'Apéro', icon: '🫒' },
};

/** Ordre des chips de la bibliothèque (comme la maquette). */
export const DISH_TYPE_ORDER: DishType[] = ['main', 'starter', 'dessert', 'cake', 'apero'];

// ── Origine d'une recette ────────────────────────────────────────────────────

export function originLabel(origin: string): string {
  switch (origin) {
    case 'paper':
      return 'origine livre de recettes';
    case 'brief':
      return 'créée par brief';
    case 'ai_suggested':
      return 'proposition IA';
    default:
      return origin;
  }
}

// ── Régime & appétit ─────────────────────────────────────────────────────────

export const DIETS: Record<Diet, string> = {
  omnivore: 'Omnivore',
  flexitarian: 'Flexitarien',
  vegetarian: 'Végétarien',
  vegan: 'Végan',
  pescatarian: 'Pescétarien',
};

export const APPETITES: Record<Appetite, string> = {
  small: 'Petit',
  normal: 'Normal',
  large: 'Gros',
};

// ── Adéquation par personne ──────────────────────────────────────────────────

export const SUITABILITY: Record<Suitability, { chip: string; label: string }> = {
  ok: { chip: 'ok', label: 'OK' },
  adaptable: { chip: 'warn', label: 'Adaptable' },
  not_ok: { chip: 'bad', label: 'À éviter' },
};

// ── Identités visuelles des membres ──────────────────────────────────────────
// Mapping NEUTRE par index dans la liste API : membre 0 → a, membre 1 → b,
// cycle au-delà. Jamais de prénom en dur.

export interface MemberTone {
  cls: 'm-a' | 'm-b';
  fill: string;
}

export function memberTone(index: number): MemberTone {
  return index % 2 === 0
    ? { cls: 'm-a', fill: 'var(--member-a-fill)' }
    : { cls: 'm-b', fill: 'var(--member-b-fill)' };
}

// ── Vignette de secours (emoji + dégradé dérivés du titre, comme la maquette) ─

export interface Thumb {
  e: string;
  bg: string;
}

const TYPE_THUMB: Record<DishType, Thumb> = {
  main: { e: '🍲', bg: 'linear-gradient(150deg,#e0c3a8,#cf9e77)' },
  starter: { e: '🥣', bg: 'linear-gradient(150deg,#eccf9e,#d9a85e)' },
  dessert: { e: '🍮', bg: 'linear-gradient(150deg,#e6d7e0,#c9a8bd)' },
  cake: { e: '🍰', bg: 'linear-gradient(150deg,#e3c9dd,#c294ba)' },
  apero: { e: '🫒', bg: 'linear-gradient(150deg,#e8d9ab,#cdb96a)' },
};

export function photoFor(title: string, dishType: DishType): Thumb {
  const d = (title || '').toLowerCase();
  if (/cabillaud|maquereau|sardine|poisson|thon|saumon|papillote/.test(d))
    return { e: '🐟', bg: 'linear-gradient(150deg,#bcd6e3,#8fb6cc)' };
  if (/burger/.test(d)) return { e: '🍔', bg: 'linear-gradient(150deg,#e5c4b0,#cf9a7e)' };
  if (/poulet|dinde|volaille|blanquette/.test(d))
    return { e: '🍗', bg: 'linear-gradient(150deg,#e8cfa6,#d8ab6e)' };
  if (/lentille|pois chiche|chili|haricot|curry|buddha|quinoa|taboulé|niçoise|salade|soupe/.test(d))
    return { e: '🥗', bg: 'linear-gradient(150deg,#d3e2b4,#b0cd82)' };
  if (/gratin|courgette|quiche|tajine|risotto|pizza|omelette/.test(d))
    return { e: '🥘', bg: 'linear-gradient(150deg,#cfe0c0,#a7c88f)' };
  return TYPE_THUMB[dishType] ?? { e: '🍲', bg: 'linear-gradient(150deg,#e0c3a8,#cf9e77)' };
}

// ── Nutri (équilibre A–E) ────────────────────────────────────────────────────

export const GRADES = ['a', 'b', 'c', 'd', 'e'] as const;
export type Grade = (typeof GRADES)[number];

export function asGrade(value: string | null | undefined): Grade | null {
  const v = (value || '').trim().toLowerCase();
  return (GRADES as readonly string[]).includes(v) ? (v as Grade) : null;
}

export const GRADE_COLOR: Record<Grade, string> = {
  a: 'var(--n-a)',
  b: 'var(--n-b)',
  c: 'var(--n-c)',
  d: 'var(--n-d)',
  e: 'var(--n-e)',
};

/** Largeur de barre par note (fiche recette, comme la maquette). */
export const GRADE_WIDTH: Record<Grade, number> = { a: 16, b: 34, c: 52, d: 70, e: 88 };

// ── Divers ───────────────────────────────────────────────────────────────────

/** Unités du MLD → abréviations françaises d'affichage. */
const UNIT_FR: Record<string, string> = {
  g: 'g',
  kg: 'kg',
  ml: 'ml',
  cl: 'cl',
  l: 'l',
  piece: '',
  tsp: 'c. à c.',
  tbsp: 'c. à s.',
  pinch: 'pincée(s)',
  clove: 'gousse(s)',
  bunch: 'botte(s)',
  packet: 'sachet/boîte',
  slice: 'tranche(s)',
  glass: 'verre(s)',
  none: '',
};

export function formatQuantity(quantity: number | null, unit: string): string {
  const u = UNIT_FR[unit] ?? unit;
  if (quantity == null) return '—';
  const q = Number.isInteger(quantity) ? String(quantity) : String(quantity).replace('.', ',');
  return u ? `${q} ${u}` : q;
}

/** Colonne quantité du détail : vide si pas de quantité normalisée, ou si le
    libellé source l'embarque déjà (« 2 gousses d'ail… »). */
export function quantityColumn(originalLabel: string, quantity: number | null, unit: string): string {
  if (quantity == null || /^\s*[0-9¼½¾]/.test(originalLabel)) return '';
  return formatQuantity(quantity, unit);
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n > 1 ? 's' : ''}`;
}
