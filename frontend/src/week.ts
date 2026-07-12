/** Utils de l'onglet Semaine : dates (lundi, libellés français), catégorie
    protéine des dîners, libellés des motifs de libération. Sans dépendance,
    testable à part — les dates sont manipulées en fuseau LOCAL (le planning
    est un calendrier du foyer, pas un instant UTC). */

import type { FreedReason, WeekDayName } from './types';

// ── Dates ────────────────────────────────────────────────────────────────────

export const DAYS_FR = [
  'Lundi',
  'Mardi',
  'Mercredi',
  'Jeudi',
  'Vendredi',
  'Samedi',
  'Dimanche',
] as const;

/** Jour API → index lundi=0 … dimanche=6 (aligne un repas sur DAYS_FR). */
export const DAY_INDEX: Record<WeekDayName, number> = {
  monday: 0,
  tuesday: 1,
  wednesday: 2,
  thursday: 3,
  friday: 4,
  saturday: 5,
  sunday: 6,
};

const MONTHS_FR = [
  'janv.',
  'févr.',
  'mars',
  'avr.',
  'mai',
  'juin',
  'juil.',
  'août',
  'sept.',
  'oct.',
  'nov.',
  'déc.',
] as const;

/** `YYYY-MM-DD` → Date locale à minuit. */
export function parseISODate(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

/** Date locale → `YYYY-MM-DD` (sans passer par UTC). */
export function toISODate(date: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}`;
}

/** Le lundi de la semaine contenant `date`. */
export function mondayOf(date: Date): Date {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d;
}

export function addDaysISO(iso: string, days: number): string {
  const d = parseISODate(iso);
  d.setDate(d.getDate() + days);
  return toISODate(d);
}

/** « 14 juil. » */
export function formatDayMonth(iso: string): string {
  const d = parseISODate(iso);
  return `${d.getDate()} ${MONTHS_FR[d.getMonth()]}`;
}

/** « 14 – 20 juil. » (mois commun) ou « 30 juin – 6 juil. ». */
export function formatRange(startIso: string, endIso: string): string {
  const start = parseISODate(startIso);
  const end = parseISODate(endIso);
  if (start.getMonth() === end.getMonth()) {
    return `${start.getDate()} – ${end.getDate()} ${MONTHS_FR[end.getMonth()]}`;
  }
  return `${formatDayMonth(startIso)} – ${formatDayMonth(endIso)}`;
}

/** Libellé relatif de la semaine affichée (`.wlabel` de la maquette). */
export function weekLabel(startIso: string, currentMondayIso: string): string {
  if (startIso === currentMondayIso) return 'Cette semaine';
  if (startIso === addDaysISO(currentMondayIso, -7)) return 'Semaine passée';
  if (startIso === addDaysISO(currentMondayIso, 7)) return 'Semaine prochaine';
  return `Semaine du ${formatDayMonth(startIso)}`;
}

// ── Motifs de libération d'un repas ──────────────────────────────────────────

export const FREED_REASONS: Record<FreedReason, string> = {
  leftovers: '🍽 Restes',
  fast_food: '🍔 Fast-food',
  restaurant: '🍕 Resto',
  other_recipe: '🥗 Autre recette',
};

// ── Répartition par protéine (bandeau récap) ─────────────────────────────────

export type Protein = 'poisson' | 'boeuf' | 'poulet' | 'porc' | 'vege' | 'autre';

export const PROTEINS: Record<Protein, { emoji: string; label: string }> = {
  poisson: { emoji: '🐟', label: 'poisson' },
  boeuf: { emoji: '🥩', label: 'bœuf' },
  poulet: { emoji: '🍗', label: 'poulet' },
  porc: { emoji: '🥓', label: 'porc' },
  vege: { emoji: '🌱', label: 'végé' },
  autre: { emoji: '🍽️', label: 'autre' },
};

/** Ordre de départage à fréquence égale (comme la maquette). */
export const PROTEIN_ORDER: Protein[] = ['poisson', 'poulet', 'boeuf', 'porc', 'vege', 'autre'];

/** Catégorise un dîner par sa protéine principale, sur le titre + les tags
    (heuristique regex de la maquette — pas de LLM ici). */
export function proteinOf(title: string, tags: string[] = []): Protein {
  const d = `${title} ${tags.join(' ')}`.toLowerCase();
  if (/cabillaud|saumon|sardine|maquereau|thon|papillote|poisson/.test(d)) return 'poisson';
  if (/bœuf|boeuf|burger|steak|bourguignon|con carne/.test(d)) return 'boeuf';
  if (/poulet|dinde|volaille|escalope/.test(d)) return 'poulet';
  if (/porc|jambon|lardon|saucisse|bacon/.test(d)) return 'porc';
  if (
    /lentille|pois chiche|chili sin|curry de légumes|quinoa|soupe|gratin|quiche|risotto|omelette|tofu|légume|végé/.test(
      d,
    )
  ) {
    return 'vege';
  }
  return 'autre';
}
