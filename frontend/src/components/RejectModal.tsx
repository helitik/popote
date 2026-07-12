import { useState } from 'react';

import * as api from '../api';
import { Modal } from './Modal';

interface Props {
  recipeId: number;
  onClose: () => void;
  /** Le refus est enregistré côté serveur (status=rejected + motif). */
  onRejected: () => void;
}

/** Popin « Refuser » d'une recette proposée — motif optionnel (rejection_reason). */
export function RejectModal({ recipeId, onClose, onRejected }: Props) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const confirm = () => {
    setBusy(true);
    setErrorMsg('');
    api
      .rejectRecipe(recipeId, reason.trim() || undefined)
      .then(() => {
        onRejected();
        onClose();
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : 'Le refus a échoué.');
        setBusy(false);
      });
  };

  return (
    <Modal title="Refuser la proposition" onClose={onClose} maxWidth={480}>
      <p className="hint">
        Popote ne reproposera plus cette recette. Un motif aide l'IA à affiner ses prochaines
        idées (optionnel).
      </p>
      <div className="field">
        <label htmlFor="rejectReason">
          Motif <span className="opt">— optionnel</span>
        </label>
        <textarea
          id="rejectReason"
          className="free-comment"
          style={{ minHeight: 72, resize: 'vertical', lineHeight: 1.5 }}
          placeholder="Ex. trop long en semaine, pas fan de sardines, déjà mangé récemment…"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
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
        <button className="btn danger-ghost" onClick={confirm} disabled={busy}>
          {busy ? 'Refus…' : '✕ Refuser'}
        </button>
      </div>
    </Modal>
  );
}
