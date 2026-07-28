import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { FinishModal } from '../components/FinishModal';
import type { AdaptResolution } from '../types';
import { formatQuantity, plural } from '../ui';

interface Props {
  resolution: AdaptResolution;
  /** Résolution en cours de rechargement (changement de portions). */
  loading: boolean;
  /** Changement de portions : re-résolution serveur (prorata), progression conservée. */
  onServings: (n: number) => void;
  onBack: () => void;
  /** Sortie du flux (popin de fin fermée ou enregistrée) : retour à la fiche. */
  onExit: () => void;
}

/** État d'un minuteur d'étape : secondes restantes, ou terminé. */
type TimerState = number | 'finished';

function mmss(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60);
  const s = totalSeconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export function CookScreen({ resolution, loading, onServings, onBack, onExit }: Props) {
  const steps = [...resolution.steps].sort((a, b) => a.position - b.position);
  const [doneSteps, setDoneSteps] = useState<ReadonlySet<number>>(new Set());
  const [checkedIngs, setCheckedIngs] = useState<ReadonlySet<number>>(new Set());
  const [timers, setTimers] = useState<Record<number, TimerState>>({});
  const [finishOpen, setFinishOpen] = useState(false);

  // ── Wake lock : écran allumé pendant la cuisine ────────────────────────────
  useEffect(() => {
    let sentinel: WakeLockSentinel | null = null;
    let disposed = false;
    const acquire = async () => {
      try {
        if (document.visibilityState !== 'visible') return;
        const s = await navigator.wakeLock?.request('screen');
        if (disposed) s?.release().catch(() => {});
        else sentinel = s ?? null;
      } catch {
        /* wake lock indisponible : pas bloquant */
      }
    };
    void acquire();
    const onVisibility = () => {
      if (document.visibilityState === 'visible') void acquire();
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      disposed = true;
      document.removeEventListener('visibilitychange', onVisibility);
      sentinel?.release().catch(() => {});
    };
  }, []);

  // ── Minuteurs : un tick par seconde tant qu'au moins un tourne ─────────────
  const anyRunning = Object.values(timers).some((t) => typeof t === 'number');
  useEffect(() => {
    if (!anyRunning) return;
    const id = window.setInterval(() => {
      setTimers((cur) => {
        const next: Record<number, TimerState> = {};
        for (const [k, v] of Object.entries(cur)) {
          next[Number(k)] = typeof v === 'number' ? (v <= 1 ? 'finished' : v - 1) : v;
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [anyRunning]);

  // Vibration à la fin d'un minuteur (transition compte à rebours → terminé).
  const prevTimers = useRef(timers);
  useEffect(() => {
    for (const [k, v] of Object.entries(timers)) {
      if (v === 'finished' && prevTimers.current[Number(k)] !== 'finished') {
        navigator.vibrate?.(200);
      }
    }
    prevTimers.current = timers;
  }, [timers]);

  const toggleTimer = (stepIdx: number, durationMin: number) => {
    setTimers((cur) => {
      const next = { ...cur };
      if (stepIdx in next) delete next[stepIdx]; // annulation / remise à zéro
      else next[stepIdx] = durationMin * 60;
      return next;
    });
  };

  const toggleStep = (idx: number) => {
    setDoneSteps((cur) => {
      const next = new Set(cur);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const toggleIng = (idx: number) => {
    setCheckedIngs((cur) => {
      const next = new Set(cur);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const total = steps.length;
  const done = doneSteps.size;
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  // Personne de coché à l'adaptation : rien n'a été adapté, on le dit tel quel.
  const names = resolution.member_verdicts.map((v) => v.name).join(' · ');
  // Sans portions de base, le prorata est impossible : on n'affiche ni le
  // nombre de portions ni le stepper (les quantités ne bougeraient pas).
  const scalable = resolution.base_servings != null;

  // Ingrédients : groupes (group_label) rendus en sous-titres, comme la fiche.
  const ingredientRows: ReactNode[] = [];
  let lastGroup: string | null = null;
  resolution.ingredients.forEach((ing, idx) => {
    if (ing.group_label && ing.group_label !== lastGroup) {
      ingredientRows.push(
        <div
          key={`g-${ing.id}`}
          className="faint"
          style={{
            fontSize: 11,
            fontWeight: 650,
            letterSpacing: '.07em',
            textTransform: 'uppercase',
            margin: '8px 0 2px',
            padding: '0 4px',
          }}
        >
          {ing.group_label}
        </div>,
      );
    }
    lastGroup = ing.group_label;
    ingredientRows.push(
      <label className="cook-ing" key={ing.id}>
        <input type="checkbox" checked={checkedIngs.has(idx)} onChange={() => toggleIng(idx)} />
        <span className="q">{ing.quantity != null ? formatQuantity(ing.quantity, ing.unit) : ''}</span>
        <span className="n">
          {ing.substitution ? (
            <>
              <b>{ing.substitution.to_label}</b>
              <span className="orig">{ing.original_label}</span>
            </>
          ) : (
            ing.canonical_name || ing.original_label
          )}
          {ing.optional && <span className="faint"> (optionnel)</span>}
        </span>
      </label>,
    );
  });

  return (
    <section className="screen active" id="cuisine">
      <div className="row" style={{ marginBottom: 14 }}>
        <button className="btn ghost" onClick={onBack}>
          ← Retour à l'adaptation
        </button>
      </div>
      <div className="screen-head" style={{ marginBottom: 18 }}>
        <div>
          <div className="eyebrow">👨‍🍳 Mode cuisine · pas à pas</div>
          <h1>{resolution.title}</h1>
          <p className="sub">
            {names ? <>Adaptée pour {names}</> : <>Recette d’origine · sans adaptation</>}
            {scalable && <> · {plural(resolution.servings, 'portion')}</>}
          </p>
        </div>
        <div className="cook-progress">
          <div className="bar">
            <i style={{ width: `${pct}%`, background: 'var(--ok)' }} />
          </div>
          <span className="pct">
            {done} / {total}
          </span>
        </div>
      </div>

      <div
        className="grid"
        id="cuisineGrid"
        style={{ gridTemplateColumns: '.82fr 1.18fr', gap: 24 }}
      >
        <div className="stack" style={{ gap: 18, alignSelf: 'start' }}>
        <div className="card" style={{ padding: 18 }}>
          <div className="row between" style={{ marginBottom: 12, gap: 8 }}>
            <h3 style={{ fontSize: 15 }}>
              🧺 Ingrédients
              {scalable && (
                <span className="faint" style={{ fontWeight: 400, fontSize: 13 }}>
                  {' '}
                  · {plural(resolution.servings, 'portion')}
                </span>
              )}
            </h3>
            {scalable && (
              <div className="portions">
                {loading && (
                  <span
                    className="spinner"
                    style={{ width: 14, height: 14, borderWidth: 2, marginRight: 4 }}
                    aria-label="Quantités en cours d'ajustement"
                  />
                )}
                <button
                  aria-label="Une portion de moins"
                  disabled={resolution.servings <= 1}
                  onClick={() => onServings(resolution.servings - 1)}
                >
                  −
                </button>
                <button
                  aria-label="Une portion de plus"
                  disabled={resolution.servings >= 8}
                  onClick={() => onServings(resolution.servings + 1)}
                >
                  +
                </button>
              </div>
            )}
          </div>
          {ingredientRows.length > 0 ? (
            ingredientRows
          ) : (
            <p className="faint" style={{ fontSize: 13 }}>
              Aucun ingrédient renseigné.
            </p>
          )}
        </div>

        {resolution.tips.length > 0 && (
          <div className="card" style={{ padding: 18 }}>
            <h3 style={{ fontSize: 15, marginBottom: 6 }}>💡 Astuces du foyer</h3>
            <p className="faint" style={{ fontSize: 12.5, marginBottom: 12 }}>
              Ce que le foyer a retenu en cuisinant ce plat.
            </p>
            <div className="stack" style={{ gap: 8 }}>
              {resolution.tips.map((t, i) => (
                <div className="tip" key={i}>
                  <span className="ti">💡</span>
                  <span className="tx">{t}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        </div>

        <div className="card" style={{ padding: 18 }}>
          <div className="row between" style={{ marginBottom: 6 }}>
            <h3 style={{ fontSize: 15 }}>Étapes</h3>
            <span className="faint" style={{ fontSize: 13 }}>
              {done} / {total} terminées
            </span>
          </div>

          {resolution.warnings.length > 0 && (
            <div className="callout warn" style={{ margin: '6px 0 10px' }}>
              <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 5 }}>
                {resolution.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {steps.map((s, idx) => {
            const isDone = doneSteps.has(idx);
            const timer = timers[idx];
            return (
              <div className={`cook-step${isDone ? ' done' : ''}`} key={s.position}>
                <button
                  className="cook-check"
                  aria-pressed={isDone}
                  aria-label={`Étape ${idx + 1} ${isDone ? 'faite' : 'à faire'}`}
                  onClick={() => toggleStep(idx)}
                >
                  {isDone ? '✓' : idx + 1}
                </button>
                <div>
                  <div
                    className="cook-text"
                    onClick={() => toggleStep(idx)}
                    style={{ cursor: 'pointer' }}
                  >
                    {s.instruction}
                  </div>
                  {s.safety_alert && <div className="cook-alert">{s.safety_alert}</div>}
                  {s.duration_min != null && s.duration_min > 0 && (
                    <button
                      className={`cook-timer${
                        timer === 'finished' ? ' finished' : timer != null ? ' running' : ''
                      }`}
                      onClick={() => toggleTimer(idx, s.duration_min ?? 0)}
                      title={
                        timer == null
                          ? 'Lancer le minuteur'
                          : timer === 'finished'
                            ? 'Réinitialiser'
                            : 'Annuler le minuteur'
                      }
                    >
                      {timer === 'finished'
                        ? '⏱ terminé'
                        : timer != null
                          ? `⏱ ${mmss(timer)}`
                          : `⏱ ${s.duration_min} min`}
                    </button>
                  )}
                </div>
              </div>
            );
          })}

          <div className="row" style={{ gap: 10, marginTop: 18, justifyContent: 'flex-end' }}>
            <button className="btn ok" disabled={done < total} onClick={() => setFinishOpen(true)}>
              ✓ Terminer la recette
            </button>
          </div>
        </div>
      </div>

      {finishOpen && (
        <FinishModal recipeId={resolution.recipe_id} onClose={onExit} onSaved={onExit} />
      )}
    </section>
  );
}
