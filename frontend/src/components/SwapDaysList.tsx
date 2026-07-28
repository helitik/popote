import { useState } from 'react';

import * as api from '../api';
import type { MealOut, WeekPlanOut } from '../types';
import { photoFor } from '../ui';
import { DAYS_FR, DAY_INDEX, formatDayMonth } from '../week';

interface Props {
  /** Le dîner d'où part l'échange. */
  meal: MealOut;
  plan: WeekPlanOut;
  todayIso: string;
  /** Semaine renvoyée par le serveur (les deux dîners et leurs tups recalés). */
  onSwapped: (plan: WeekPlanOut) => void;
}

/** Ce qu'on lit sur la ligne d'un jour : son plat, ou son état s'il n'y en a pas. */
function dishLabel(meal: MealOut, isPast: boolean): string {
  if (meal.freed) return isPast ? 'Dîner non réalisé' : 'Soir libre';
  return meal.recipe?.title ?? 'Plat à choisir';
}

/** Les autres dîners de la semaine, un clic pour permuter les deux menus. Les
    jours passés sont proposés eux aussi — on corrige après coup une semaine où
    deux repas ont été inversés. */
export function SwapDaysList({ meal, plan, todayIso, onSwapped }: Props) {
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const others = plan.meals.filter((m) => m.meal_type === 'dinner' && m.id !== meal.id);

  const swap = (targetId: number) => {
    if (busy) return;
    setBusy(true);
    setErrorMsg('');
    api
      .swapMeals(meal.id, targetId)
      .then(onSwapped)
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : "L'échange a échoué.");
        setBusy(false);
      });
  };

  return (
    <>
      <div className="pick-list">
        {others.map((other) => {
          const label = dishLabel(other, other.date < todayIso);
          const thumb = photoFor(other.recipe?.title ?? '', other.recipe?.dish_type ?? 'main');
          // Un soir libéré garde sa recette en base : on affiche quand même 🌙,
          // comme la ligne du planning.
          const photo = other.freed ? null : other.recipe?.photo_url;
          return (
            <div className="alt" key={other.id}>
              <div
                className="em"
                style={{ background: other.freed ? 'var(--surface-2)' : thumb.bg }}
              >
                {photo != null ? <img src={photo} alt="" /> : other.freed ? '🌙' : thumb.e}
              </div>
              <div style={{ minWidth: 0 }}>
                <div className="t">
                  {DAYS_FR[DAY_INDEX[other.day]]}
                  <small className="faint" style={{ fontWeight: 500 }}>
                    {' '}
                    · {formatDayMonth(other.date)}
                  </small>
                  {other.date === todayIso && (
                    <span className="today-badge" style={{ marginLeft: 7 }}>
                      Aujourd'hui
                    </span>
                  )}
                </div>
                <div className="swap-dish">{label}</div>
              </div>
              <button className="btn primary" onClick={() => swap(other.id)} disabled={busy}>
                ⇄ Échanger
              </button>
            </div>
          );
        })}
      </div>

      {errorMsg && (
        <div className="callout error">
          <span className="i">⚠️</span>
          <div>{errorMsg}</div>
        </div>
      )}
    </>
  );
}
