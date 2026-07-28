import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import * as api from '../api';
import { ChangeMealModal } from '../components/ChangeMealModal';
import { FreeMealModal } from '../components/FreeMealModal';
import { GeneratePlanModal } from '../components/GeneratePlanModal';
import type { HouseholdVerdict, MealOut, PlanMissingDetail, WeekPlanOut } from '../types';
import { photoFor, plural } from '../ui';
import {
  DAYS_FR,
  DAY_INDEX,
  FREED_REASONS,
  PROTEINS,
  PROTEIN_ORDER,
  type Protein,
  addDaysISO,
  formatDayMonth,
  formatRange,
  mondayOf,
  parseISODate,
  proteinOf,
  toISODate,
  weekLabel,
} from '../week';

interface Props {
  active: boolean;
  onOpenRecipe: (id: number) => void;
}

/** Jour français en minuscules d'un repas (« mardi ») — titres des popins. */
function dayLabelOf(meal: MealOut): string {
  return DAYS_FR[DAY_INDEX[meal.day]].toLowerCase();
}

// ── Bandeau récap (recompté côté client à chaque rendu) ──────────────────────

function SummaryBar({ plan, isPastWeek, todayIso }: { plan: WeekPlanOut; isPastWeek: boolean; todayIso: string }) {
  const dinners = plan.meals.filter((m) => m.meal_type === 'dinner');

  if (isPastWeek) {
    let kept = 0;
    let excluded = 0;
    let skipped = 0;
    let todo = 0;
    for (const m of dinners) {
      if (m.freed) skipped++;
      else if (m.recipe?.household_verdict === 'liked') kept++;
      else if (m.recipe?.household_verdict === 'disliked') excluded++;
      else if (m.recipe) todo++;
    }
    return (
      <div className="card summary-bar" style={{ marginBottom: 16 }}>
        <span className="chip neutral">Semaine passée</span>
        <span className="chip ok">👍 {kept} gardée{kept > 1 ? 's' : ''}</span>
        {excluded > 0 && (
          <span className="chip bad">👎 {excluded} exclue{excluded > 1 ? 's' : ''}</span>
        )}
        {skipped > 0 && (
          <span className="chip neutral">🗑 {skipped} non cuisiné{skipped > 1 ? 's' : ''}</span>
        )}
        {todo > 0 && <span className="chip warn">{todo} à noter</span>}
        <span className="faint" style={{ marginLeft: 'auto', fontSize: 12.5 }}>
          Note chaque dîner : 👍 / 👎 · 🗑 si pas cuisiné
        </span>
      </div>
    );
  }

  // Répartition des dîners non libérés par protéine / végé.
  const counts = new Map<Protein, number>();
  for (const m of dinners) {
    if (m.freed || !m.recipe) continue;
    const p = proteinOf(m.recipe.title, m.recipe.tags);
    counts.set(p, (counts.get(p) ?? 0) + 1);
  }
  const keys = [...counts.keys()].sort(
    (a, b) =>
      (counts.get(b) ?? 0) - (counts.get(a) ?? 0) ||
      PROTEIN_ORDER.indexOf(a) - PROTEIN_ORDER.indexOf(b),
  );
  // Tups dédiés encore à préparer (midis « dedicated_lunch » non passés).
  const tups = plan.meals.filter(
    (m) =>
      m.meal_type === 'leftover_lunch' &&
      m.leftover_role === 'dedicated_lunch' &&
      !m.freed &&
      m.date >= todayIso,
  ).length;

  return (
    <div className="card summary-bar" style={{ marginBottom: 16 }}>
      {keys.length === 0 && <span className="faint">Aucun dîner planifié</span>}
      {keys.map((k) => (
        <span key={k} className="chip neutral" style={{ fontWeight: 600 }}>
          {PROTEINS[k].emoji} {counts.get(k)}× {PROTEINS[k].label}
        </span>
      ))}
      {plan.variety_score != null && (
        <span className="chip neutral" title={plan.variety_justification ?? undefined}>
          Variété {Math.round(plan.variety_score * 100)} %
        </span>
      )}
      {tups > 0 && <span className="chip brand">🥡 {plural(tups, 'tup')} à préparer</span>}
    </div>
  );
}

// ── Ligne repas ──────────────────────────────────────────────────────────────

function MealRow({
  meal,
  isPast,
  showKicker,
  canSwap,
  tup,
  onOpenRecipe,
  onEdit,
  onFree,
  onUnfree,
  onVerdict,
}: {
  meal: MealOut;
  isPast: boolean;
  showKicker: boolean;
  /** La semaine a ≥ 2 dîners : un jour passé peut encore être échangé. */
  canSwap: boolean;
  /** Pour un dîner : le tup dédié du lendemain qu'il génère (s'il existe). */
  tup: MealOut | null;
  onOpenRecipe: (id: number) => void;
  onEdit: (meal: MealOut) => void;
  onFree: (meal: MealOut) => void;
  onUnfree: (meal: MealOut) => void;
  onVerdict: (recipeId: number, verdict: HouseholdVerdict) => void;
}) {
  const isMidi = meal.meal_type === 'leftover_lunch';
  const kicker = showKicker ? (
    <div className={`meal-kicker ${isMidi ? 'midi-k' : 'diner-k'}`}>
      {isMidi ? '☀️ Midi · préparé la veille' : '🌙 Dîner'}
    </div>
  ) : null;

  if (meal.freed) {
    const label = isPast
      ? isMidi
        ? 'Midi non préparé'
        : 'Dîner non réalisé'
      : isMidi
        ? 'Midi libre'
        : 'Soir libre';
    const hasNote = meal.freed_reason != null || (meal.comment ?? '') !== '';
    return (
      <div className="meal-row">
        <div className="photo-thumb" style={{ background: 'var(--surface-2)' }}>
          {isMidi ? '☀️' : '🌙'}
        </div>
        <div className="meal-content">
          {kicker}
          <div className="row wrap between" style={{ gap: 8 }}>
            <div className="row wrap" style={{ gap: 9 }}>
              <span className="dish" style={{ color: 'var(--ink-soft)' }}>
                {label}
              </span>
              {meal.freed_reason != null && (
                <span className="chip brand" style={{ fontSize: 12 }}>
                  {FREED_REASONS[meal.freed_reason]}
                </span>
              )}
              {(meal.comment ?? '') !== '' && (
                <span className="chip neutral" style={{ fontSize: 12 }}>
                  {meal.comment}
                </span>
              )}
              {!hasNote && (
                <span className="faint" style={{ fontSize: 12.5 }}>
                  sans note
                </span>
              )}
            </div>
            <div className="row" style={{ gap: 6 }}>
              <button className="mini-btn" onClick={() => onFree(meal)}>
                ✏️ Modifier
              </button>
              {isPast ? (
                <button className="mini-btn" onClick={() => onUnfree(meal)}>
                  ↺ Rétablir
                </button>
              ) : (
                <button className="mini-btn" onClick={() => onEdit(meal)}>
                  🍲 Planifier
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Tup « à choisir » : midi dédié créé après un changement de dîner, sans recette.
  if (meal.recipe == null) {
    return (
      <div className="meal-row">
        <div className="photo-thumb" style={{ background: 'var(--surface-2)' }}>
          🥡
        </div>
        <div className="meal-content">
          {kicker}
          <div className="row wrap between" style={{ gap: 8 }}>
            <span className="dish" style={{ color: 'var(--ink-soft)' }}>
              Tup à choisir
            </span>
            {!isPast && (
              <button className="mini-btn" onClick={() => onEdit(meal)}>
                ✏️ Modifier
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  const recipe = meal.recipe;
  const thumb = photoFor(recipe.title, recipe.dish_type);
  const verdict = recipe.household_verdict;

  return (
    <div className="meal-row">
      <div className="photo-thumb" style={{ background: thumb.bg }}>
        {recipe.photo_url ? <img src={recipe.photo_url} alt="" /> : thumb.e}
      </div>
      <div className="meal-content">
        {kicker}
        <div
          className="dish"
          role="button"
          tabIndex={0}
          style={{ cursor: 'pointer' }}
          title={meal.why ?? undefined}
          onClick={() => onOpenRecipe(recipe.id)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onOpenRecipe(recipe.id);
            }
          }}
        >
          {recipe.title}
        </div>
        <div className="row wrap between" style={{ gap: 6, marginTop: 8 }}>
          <div className="row wrap" style={{ gap: 5 }}>
            {recipe.tags.slice(0, 3).map((t) => (
              <span key={t} className="chip neutral" style={{ fontSize: 11, padding: '2px 7px' }}>
                {t}
              </span>
            ))}
            {tup != null && (
              <span className="faint" style={{ fontSize: 12.5 }}>
                🥡 À préparer aussi ce soir : {tup.recipe?.title ?? 'tup à choisir'} (pour demain
                midi)
              </span>
            )}
          </div>
          {isPast ? (
            <div className="row" style={{ gap: 6 }}>
              <span className="cooked" style={{ marginRight: 2 }}>
                ✓ {isMidi ? 'préparé' : 'cuisiné'}
              </span>
              <button
                className={`mini-btn thumb${verdict === 'liked' ? ' sel-up' : ''}`}
                title="On a aimé — à garder"
                onClick={() => onVerdict(recipe.id, verdict === 'liked' ? 'to_try' : 'liked')}
              >
                👍
              </button>
              <button
                className={`mini-btn thumb${verdict === 'disliked' ? ' sel-down' : ''}`}
                title="Pas pour nous — exclure"
                onClick={() => onVerdict(recipe.id, verdict === 'disliked' ? 'to_try' : 'disliked')}
              >
                👎
              </button>
              <button
                className="mini-btn"
                title={`Finalement pas ${isMidi ? 'préparé' : 'cuisiné'}`}
                onClick={() => onFree(meal)}
              >
                🗑
              </button>
              {!isMidi && canSwap && (
                <button
                  className="mini-btn"
                  title="Échanger ce menu avec celui d'un autre jour"
                  onClick={() => onEdit(meal)}
                >
                  ⇄
                </button>
              )}
            </div>
          ) : (
            <div className="row" style={{ gap: 6 }}>
              <button className="mini-btn" onClick={() => onEdit(meal)}>
                ✏️ Modifier
              </button>
              <button className="mini-btn" title="Libérer" onClick={() => onFree(meal)}>
                🗑
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Écran ────────────────────────────────────────────────────────────────────

export function WeekScreen({ active, onOpenRecipe }: Props) {
  const [searchParams, setSearchParams] = useSearchParams();

  const todayIso = toISODate(new Date());
  const currentMonday = toISODate(mondayOf(new Date()));

  // Semaine affichée = query param `?semaine=YYYY-MM-DD`, recalé au lundi.
  const rawStart = searchParams.get('semaine');
  let start = currentMonday;
  if (rawStart != null && /^\d{4}-\d{2}-\d{2}$/.test(rawStart)) {
    const d = parseISODate(rawStart);
    if (!Number.isNaN(d.getTime())) start = toISODate(mondayOf(d));
  }

  const [plan, setPlan] = useState<WeekPlanOut | null>(null);
  const [missing, setMissing] = useState<PlanMissingDetail | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);
  const [pickerMeal, setPickerMeal] = useState<MealOut | null>(null);
  const [freeTarget, setFreeTarget] = useState<MealOut | null>(null);
  // Planification manuelle : null (fermée), 'create' (semaine vierge) ou
  // 'regenerate' (remplace un plan existant, force=true).
  const [genMode, setGenMode] = useState<null | 'create' | 'regenerate'>(null);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    setLoadError(false);
    api
      .getPlan(start)
      .then((p) => {
        if (cancelled) return;
        setPlan(p);
        setMissing(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof api.ApiError && err.status === 404 && err.detail != null) {
          setMissing(err.detail as PlanMissingDetail);
          setPlan(null);
        } else {
          setLoadError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [active, start, reloadTick]);

  // On ne rend que la semaine demandée (les réponses d'une autre semaine,
  // encore en vol ou obsolètes, sont ignorées à l'affichage).
  const shown = plan != null && plan.start_date === start ? plan : null;
  const shownMissing = missing != null && missing.start_date === start ? missing : null;
  const loading = shown == null && shownMissing == null && !loadError;

  // ── Navigation par pas d'une semaine. Vers l'avant c'est toujours ouvert :
  // on peut atteindre une semaine à venir non encore générée pour la planifier
  // sans attendre le cron. Vers l'arrière on s'arrête au bord du passé vide —
  // tant qu'on reste ≥ semaine courante, ou qu'il existe une semaine générée
  // plus ancienne (le 404 « riche » la signale via prev_start). ──
  const refPrev = shown?.prev_start ?? shownMissing?.prev_start ?? null;
  const prevStep = addDaysISO(start, -7);
  const nextStep = addDaysISO(start, 7);
  const prevTarget = prevStep >= currentMonday || refPrev != null ? prevStep : null;
  const nextTarget = nextStep;

  const goToWeek = (iso: string) => {
    const next = new URLSearchParams(searchParams);
    if (iso === currentMonday) next.delete('semaine');
    else next.set('semaine', iso);
    setSearchParams(next);
  };

  const label = weekLabel(start, currentMonday);
  const range = shown
    ? formatRange(shown.start_date, shown.end_date)
    : formatRange(start, addDaysISO(start, 6));
  const isPastWeek = start < currentMonday;
  const isFutureWeek = start > currentMonday;
  // Un échange de jours suppose au moins deux dîners à permuter. Sur un jour
  // passé c'est le seul geste possible (le plat, lui, ne change plus) : la
  // rangée d'actions gagne un ⇄ qui ouvre la popin « Modifier ».
  const canSwapDays = (shown?.meals.filter((m) => m.meal_type === 'dinner').length ?? 0) > 1;

  // ── Mises à jour locales (optimistic UI léger, réponse serveur) ─────────────

  const applyMeal = (updated: MealOut) => {
    setPlan((prev) =>
      prev == null
        ? prev
        : { ...prev, meals: prev.meals.map((m) => (m.id === updated.id ? updated : m)) },
    );
  };

  const applyVerdict = (recipeId: number, verdict: HouseholdVerdict) => {
    api
      .patchRecipe(recipeId, { household_verdict: verdict })
      .then((card) => {
        // Verdict GLOBAL par recette : toutes ses occurrences de la semaine suivent.
        setPlan((prev) =>
          prev == null
            ? prev
            : {
                ...prev,
                meals: prev.meals.map((m) =>
                  m.recipe != null && m.recipe.id === recipeId
                    ? { ...m, recipe: { ...m.recipe, household_verdict: card.household_verdict } }
                    : m,
                ),
              },
        );
      })
      .catch(() => {});
  };

  const unfree = (meal: MealOut) => {
    api.unfreeMeal(meal.id).then(applyMeal).catch(() => {});
  };

  return (
    <section className={active ? 'screen active' : 'screen'} id="semaine">
      <div className="screen-head">
        <div>
          <div className="eyebrow">Planning · {label.toLowerCase()}</div>
          <h1>La semaine du foyer</h1>
          <p className="sub">
            On cuisine une fois par jour, le soir — le midi suivant, c'est les restes.
          </p>
        </div>
        {shown != null && isFutureWeek && (
          <button className="btn" onClick={() => setGenMode('regenerate')}>
            ↻ Régénérer la semaine
          </button>
        )}
      </div>

      <div className="week-nav">
        <button
          className="btn"
          disabled={prevTarget == null}
          onClick={() => prevTarget != null && goToWeek(prevTarget)}
        >
          ← Précédente
        </button>
        <div className="wlabel">
          <span>{label}</span>
          <small>{range}</small>
        </div>
        <button
          className="btn"
          disabled={nextTarget == null}
          onClick={() => nextTarget != null && goToWeek(nextTarget)}
        >
          Suivante →
        </button>
      </div>

      {shown != null && <SummaryBar plan={shown} isPastWeek={isPastWeek} todayIso={todayIso} />}

      {loadError && (
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Impossible de charger la semaine pour le moment.</p>
        </div>
      )}

      {loading && !loadError && (
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Chargement de la semaine…</p>
        </div>
      )}

      {shownMissing != null && (
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          {start >= currentMonday ? (
            <>
              <p className="muted" style={{ maxWidth: '48ch', margin: '0 auto 16px' }}>
                Pas encore de semaine planifiée pour ces dates. Le planning se compose tout seul
                chaque semaine — ou lance-le maintenant sans attendre le cron.
              </p>
              <button className="btn primary" onClick={() => setGenMode('create')}>
                ✨ Planifier cette semaine
              </button>
            </>
          ) : (
            <p className="muted" style={{ maxWidth: '48ch', margin: '0 auto' }}>
              Aucune semaine n'a été planifiée pour ces dates.
            </p>
          )}
        </div>
      )}

      {shown != null && (
        <div className="week">
          {DAYS_FR.map((dayName, idx) => {
            const dateIso = addDaysISO(start, idx);
            const isPastDay = dateIso < todayIso;
            const isToday = dateIso === todayIso;
            const dayMeals = shown.meals.filter((m) => m.date === dateIso);
            const hasTwo = dayMeals.length > 1;
            return (
              <div
                key={dateIso}
                data-idx={idx}
                className={`card day${isPastDay ? ' past' : ''}${isToday ? ' today' : ''}`}
              >
                <div className="day-eyebrow">
                  {dayName} <small>· {formatDayMonth(dateIso)}</small>
                  {isToday && <span className="today-badge">Aujourd'hui</span>}
                </div>
                {dayMeals.length === 0 && (
                  <span className="faint" style={{ fontSize: 12.5 }}>
                    Aucun repas planifié.
                  </span>
                )}
                {dayMeals.map((meal) => (
                  <MealRow
                    key={meal.id}
                    meal={meal}
                    isPast={isPastDay}
                    showKicker={hasTwo || meal.meal_type === 'leftover_lunch'}
                    canSwap={canSwapDays}
                    tup={
                      meal.meal_type === 'dinner'
                        ? (shown.meals.find(
                            (m) =>
                              m.meal_type === 'leftover_lunch' && m.source_meal_id === meal.id,
                          ) ?? null)
                        : null
                    }
                    onOpenRecipe={onOpenRecipe}
                    onEdit={setPickerMeal}
                    onFree={setFreeTarget}
                    onUnfree={unfree}
                    onVerdict={applyVerdict}
                  />
                ))}
              </div>
            );
          })}
        </div>
      )}

      {pickerMeal != null && shown != null && (
        <ChangeMealModal
          meal={pickerMeal}
          dayLabel={dayLabelOf(pickerMeal)}
          plan={shown}
          todayIso={todayIso}
          onClose={() => setPickerMeal(null)}
          onChanged={() => setReloadTick((t) => t + 1)}
          onSwapped={setPlan}
        />
      )}
      {freeTarget != null && (
        <FreeMealModal
          meal={freeTarget}
          dayLabel={dayLabelOf(freeTarget)}
          isPast={freeTarget.date < todayIso}
          onClose={() => setFreeTarget(null)}
          onSaved={applyMeal}
        />
      )}
      {genMode != null && (
        <GeneratePlanModal
          startDate={start}
          rangeLabel={range}
          mode={genMode}
          onClose={() => setGenMode(null)}
          onDone={() => setReloadTick((t) => t + 1)}
        />
      )}
    </section>
  );
}
