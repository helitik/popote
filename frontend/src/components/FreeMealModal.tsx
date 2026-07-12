import { useState } from 'react';

import * as api from '../api';
import type { FreedReason, MealOut } from '../types';
import { FREED_REASONS } from '../week';
import { Modal } from './Modal';

interface Props {
  meal: MealOut;
  /** Jour français en minuscules (« mardi ») pour le titre. */
  dayLabel: string;
  /** Jour déjà passé : la popin devient « Pas cuisiné / Pas préparé ». */
  isPast: boolean;
  onClose: () => void;
  /** Libération enregistrée — le parent met à jour le repas sans refetch complet. */
  onSaved: (updated: MealOut) => void;
}

/** Popin « 🗑 Libérer » (soir libre) / « Finalement pas cuisiné » (repas passé).
    Motif à choix unique togglable + commentaire, tous deux optionnels.
    Sert aussi à ré-éditer un repas déjà libéré (motif + commentaire pré-remplis). */
export function FreeMealModal({ meal, dayLabel, isPast, onClose, onSaved }: Props) {
  const isMidi = meal.meal_type === 'leftover_lunch';

  const [reason, setReason] = useState<FreedReason | null>(meal.freed ? meal.freed_reason : null);
  const [comment, setComment] = useState(meal.freed ? (meal.comment ?? '') : '');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const title = isPast
    ? `Pas ${isMidi ? 'préparé' : 'cuisiné'} — ${dayLabel}`
    : `Libérer le ${isMidi ? 'midi' : 'soir'} — ${dayLabel}`;
  const hint = isPast
    ? `Ce repas n'a finalement pas été ${isMidi ? 'préparé' : 'cuisiné'}. Ajoute une note si tu veux (optionnel).`
    : 'Pas de recette planifiée. Ajoute une note si tu veux (optionnel).';

  const validate = () => {
    if (busy) return;
    setBusy(true);
    setErrorMsg('');
    api
      .freeMeal(meal.id, {
        reason: reason ?? undefined,
        comment: comment.trim() || undefined,
      })
      .then((updated) => {
        onSaved(updated);
        onClose();
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : 'La libération a échoué.');
        setBusy(false);
      });
  };

  return (
    <Modal title={title} onClose={onClose} maxWidth={520}>
      <p className="hint">{hint}</p>
      <div className="field">
        <label>
          Que fait-on à la place&nbsp;? <span className="opt">— au choix, optionnel</span>
        </label>
        <div className="reasons" role="group" aria-label="Ce qu'on fait à la place">
          {(Object.keys(FREED_REASONS) as FreedReason[]).map((key) => (
            <button
              key={key}
              type="button"
              className="reason-chip"
              aria-pressed={reason === key}
              onClick={() => setReason((r) => (r === key ? null : key))}
            >
              {FREED_REASONS[key]}
            </button>
          ))}
        </div>
      </div>
      <div className="field">
        <label htmlFor="freeMealComment">
          Commentaire <span className="opt">— optionnel</span>
        </label>
        <input
          id="freeMealComment"
          className="free-comment"
          placeholder="Ex. on finit le gratin de mardi, envie de plus léger…"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              validate();
            }
          }}
          autoFocus
        />
      </div>
      {errorMsg && (
        <div className="callout error">
          <span className="i">⚠️</span>
          <div>{errorMsg}</div>
        </div>
      )}
      <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
        <button className="btn" onClick={onClose} disabled={busy}>
          Annuler
        </button>
        <button className="btn primary" onClick={validate} disabled={busy}>
          {busy ? 'Enregistrement…' : '✓ Valider'}
        </button>
      </div>
    </Modal>
  );
}
