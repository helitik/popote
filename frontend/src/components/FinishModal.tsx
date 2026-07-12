import { useState } from 'react';

import * as api from '../api';
import { Modal } from './Modal';

interface Props {
  recipeId: number;
  /** « Plus tard », ✕ ou Escape : on ferme sans rien enregistrer. */
  onClose: () => void;
  /** Verdict / photo enregistrés : retour à la fiche (rafraîchie au remontage). */
  onSaved: () => void;
}

/** Popin de fin de recette : verdict du foyer 👍/👎 + photo du plat. */
export function FinishModal({ recipeId, onClose, onSaved }: Props) {
  const [verdict, setVerdict] = useState<'liked' | 'disliked' | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);

  const save = async () => {
    setSaving(true);
    setError(false);
    try {
      if (verdict) await api.patchRecipe(recipeId, { household_verdict: verdict });
      if (file) await api.uploadRecipePhoto(recipeId, file);
      onSaved();
    } catch {
      setError(true);
      setSaving(false);
    }
  };

  return (
    <Modal title="Recette terminée 🎉" onClose={onClose} maxWidth={460}>
      <p className="hint">Bravo ! Deux petites choses pour la prochaine fois.</p>
      <div>
        <div className="field-label">Votre verdict</div>
        <div className="verdict-btns">
          <button
            className={`btn vbtn${verdict === 'liked' ? ' sel-ok' : ''}`}
            onClick={() => setVerdict('liked')}
          >
            👍 On a adoré
          </button>
          <button
            className={`btn vbtn${verdict === 'disliked' ? ' sel-bad' : ''}`}
            onClick={() => setVerdict('disliked')}
          >
            👎 Pas pour nous
          </button>
        </div>
      </div>
      <div>
        <div className="field-label">Une photo du plat ?</div>
        <label className={`photo-drop${file ? ' filled' : ''}`}>
          {file ? '✓ Photo ajoutée · changer' : '📷 Ajouter une photo'}
          <input
            type="file"
            accept="image/*"
            hidden
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
      </div>
      {error && (
        <div className="callout error">
          <span className="i">⚠</span>
          <span>Impossible d'enregistrer — réessaie.</span>
        </div>
      )}
      <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
        <button className="btn" onClick={onClose} disabled={saving}>
          Plus tard
        </button>
        <button className="btn primary" onClick={save} disabled={saving}>
          {saving ? 'Enregistrement…' : 'Enregistrer'}
        </button>
      </div>
    </Modal>
  );
}
