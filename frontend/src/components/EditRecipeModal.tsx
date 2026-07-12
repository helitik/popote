import { useRef, useState } from 'react';

import * as api from '../api';
import { Modal } from './Modal';

const EDIT_HINTS = ['🧅 Oignons → échalotes', '🧂 Réduire le sel', '🌱 Version plus végétale'];

type Phase = 'form' | 'loading' | 'done' | 'error';

interface Props {
  recipeId: number;
  onClose: () => void;
  /** La fiche a été régénérée côté serveur : l'écran recette doit se recharger. */
  onUpdated: () => void;
}

export function EditRecipeModal({ recipeId, onClose, onUpdated }: Props) {
  const [prompt, setPrompt] = useState('');
  const [applied, setApplied] = useState('');
  const [phase, setPhase] = useState<Phase>('form');
  const [errorMsg, setErrorMsg] = useState('');
  const promptRef = useRef<HTMLTextAreaElement>(null);

  const appendHint = (txt: string) => {
    setPrompt((cur) => (cur.trim() ? `${cur.trim()}\n· ${txt}` : `· ${txt}`));
    promptRef.current?.focus();
  };

  const apply = () => {
    const instr = prompt.trim();
    if (!instr) return;
    setApplied(instr);
    setPhase('loading');
    // Pas de timeout : la régénération LLM peut durer 1 à 3 minutes.
    api
      .editRecipeByPrompt(recipeId, instr)
      .then(() => {
        onUpdated();
        setPhase('done');
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : 'La mise à jour de la fiche a échoué.');
        setPhase('error');
      });
  };

  return (
    <Modal title="Modifier la fiche" onClose={onClose} maxWidth={540}>
      {phase === 'form' && (
        <>
          <p className="hint">
            Décris en langage naturel ce que Popote doit changer sur la{' '}
            <b>fiche de la recette</b> (≠ adaptation ponctuelle du soir). La fiche est régénérée —
            ingrédients, étapes, notation — et reste relisible ensuite.
          </p>
          <textarea
            ref={promptRef}
            className="free-comment addbrief"
            placeholder="Ex. Enlève les oignons et remplace-les par des échalotes · réduis le sel de moitié · ajoute des pignons grillés"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            autoFocus
          />
          <div className="reasons">
            {EDIT_HINTS.map((h) => (
              <button type="button" className="reason-chip" key={h} onClick={() => appendHint(h)}>
                {h}
              </button>
            ))}
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
            <button className="btn" onClick={onClose}>
              Annuler
            </button>
            <button className="btn primary" disabled={!prompt.trim()} onClick={apply}>
              ✨ Appliquer
            </button>
          </div>
        </>
      )}

      {phase === 'loading' && (
        <div className="gen-state">
          <div className="spinner" />
          <div>
            <div style={{ fontWeight: 650 }}>✨ Popote met la fiche à jour…</div>
            <div className="faint" style={{ fontSize: 12.5, marginTop: 3 }}>
              Réécriture des ingrédients &amp; étapes · recalcul de la notation · jugement sécurité
              par profil
            </div>
          </div>
        </div>
      )}

      {phase === 'done' && (
        <>
          <div className="callout info" style={{ marginBottom: 2 }}>
            <span className="i">✓</span>
            <div>
              <b>Fiche mise à jour.</b> Modification appliquée et re-notée.
            </div>
          </div>
          <div className="gen-card" style={{ alignItems: 'flex-start' }}>
            <div className="em" style={{ background: 'var(--brand-soft)' }}>
              ✏️
            </div>
            <div>
              <div
                className="faint"
                style={{
                  fontSize: 11,
                  fontWeight: 650,
                  letterSpacing: '.05em',
                  textTransform: 'uppercase',
                }}
              >
                Consigne appliquée
              </div>
              <div style={{ fontSize: 14, marginTop: 4 }}>« {applied} »</div>
            </div>
          </div>
          <p className="faint" style={{ fontSize: 12, margin: '2px 0 0' }}>
            Relis les ingrédients et les étapes : la notation santé a été recalculée. Rien n'est
            figé.
          </p>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 6 }}>
            <button className="btn primary" onClick={onClose}>
              Fermer
            </button>
          </div>
        </>
      )}

      {phase === 'error' && (
        <>
          <div className="callout error">
            <span className="i">⚠️</span>
            <div>
              <b>La mise à jour de la fiche a échoué.</b> {errorMsg}
            </div>
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
            <button className="btn" onClick={onClose}>
              Annuler
            </button>
            <button className="btn primary" onClick={() => setPhase('form')}>
              Réessayer
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
