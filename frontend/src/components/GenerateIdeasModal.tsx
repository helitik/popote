import { useEffect, useRef, useState } from 'react';

import * as api from '../api';
import { Modal } from './Modal';

const IDEA_HINTS = [
  '🐟 Plus de poisson',
  '🌱 Végé',
  '⏱ Rapide (< 30 min)',
  '🍱 Batch / restes',
  '🌡 Prioriser le potager',
  '💰 Économique',
];

/** Cadence de suivi du job de fond — la fournée dure ~2 min. */
const POLL_MS = 5000;

type Phase = 'form' | 'loading' | 'done' | 'error';

interface Props {
  onClose: () => void;
  /** La fournée est prête côté serveur : la liste des idées doit se recharger. */
  onReady: () => void;
}

/** Popin « ✨ Demander d'autres idées » : orientation libre optionnelle →
    fournée de candidates IA en job de fond, suivie jusqu'à done/failed. */
export function GenerateIdeasModal({ onClose, onReady }: Props) {
  const [orientation, setOrientation] = useState('');
  const [phase, setPhase] = useState<Phase>('form');
  const [errorMsg, setErrorMsg] = useState('');
  const orientationRef = useRef<HTMLTextAreaElement>(null);
  const pollRef = useRef<number | null>(null);

  const stopPolling = () => {
    if (pollRef.current != null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  // Pas de fuite d'interval si la popin (ou l'écran) est démontée en cours de route.
  useEffect(() => stopPolling, []);

  const appendHint = (txt: string) => {
    setOrientation((cur) => (cur.trim() ? `${cur.trim()}\n· ${txt}` : `· ${txt}`));
    orientationRef.current?.focus();
  };

  const fail = (msg: string) => {
    stopPolling();
    setErrorMsg(msg);
    setPhase('error');
  };

  const watchJob = (jobId: number) => {
    pollRef.current = window.setInterval(() => {
      api
        .listJobs()
        .then((jobs) => {
          const job = jobs.find((j) => j.id === jobId);
          if (!job) {
            // Jobs in-process : disparu = serveur redémarré, le suivi est perdu.
            fail('Le suivi de la fournée a été perdu — réessaie.');
            return;
          }
          if (job.status === 'done') {
            stopPolling();
            onReady();
            setPhase('done');
          } else if (job.status === 'failed') {
            fail(job.errors[job.errors.length - 1] ?? "La recherche d'idées a échoué.");
          }
        })
        .catch(() => {
          /* réseau transitoire : on retentera au prochain tick */
        });
    }, POLL_MS);
  };

  const generate = () => {
    setPhase('loading');
    api
      .generateIdeas(orientation.trim() || undefined)
      .then((res) => watchJob(res.job_id))
      .catch((err: unknown) => {
        fail(err instanceof Error ? err.message : "La recherche d'idées a échoué.");
      });
  };

  return (
    <Modal title="Demander d'autres idées" onClose={onClose} maxWidth={520}>
      {phase === 'form' && (
        <>
          <p className="hint">
            Popote pioche de nouvelles idées à partir des <b>profils du foyer</b>, du{' '}
            <b>potager &amp; des stocks</b>, de la <b>saisonnalité</b> et de l'historique. Oriente
            la recherche si tu veux un type d'idée précis (optionnel).
          </p>
          <div className="reasons">
            {IDEA_HINTS.map((h) => (
              <button type="button" className="reason-chip" key={h} onClick={() => appendHint(h)}>
                {h}
              </button>
            ))}
          </div>
          <div className="field">
            <label htmlFor="ideasInput">
              Quel type d'idées ? <span className="opt">— optionnel</span>
            </label>
            <textarea
              id="ideasInput"
              ref={orientationRef}
              className="free-comment addbrief"
              placeholder="Ex. Des plats du monde pour changer. Quelque chose avec les courgettes du jardin. Des idées de tartes salées."
              value={orientation}
              onChange={(e) => setOrientation(e.target.value)}
              autoFocus
            />
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
            <button className="btn" onClick={onClose}>
              Annuler
            </button>
            <button className="btn primary" onClick={generate}>
              ✨ Proposer
            </button>
          </div>
        </>
      )}

      {phase === 'loading' && (
        <div className="gen-state">
          <div className="spinner" />
          <div>
            <div style={{ fontWeight: 650 }}>✨ Popote cherche de nouvelles idées…</div>
            <div className="faint" style={{ fontSize: 12.5, marginTop: 3 }}>
              Sécurité grossesse jugée par profil · équilibre &amp; variété · anti-doublon avec
              l'historique
            </div>
          </div>
        </div>
      )}

      {phase === 'done' && (
        <>
          <div className="callout info">
            <span className="i">✓</span>
            <div>
              <b>Nouvelles propositions prêtes.</b> Elles s'ajoutent à la liste, déjà jugées par
              profil. À vous de relire et de trancher.
            </div>
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
            <button className="btn primary" onClick={onClose}>
              Voir les propositions
            </button>
          </div>
        </>
      )}

      {phase === 'error' && (
        <>
          <div className="callout error">
            <span className="i">⚠️</span>
            <div>
              <b>La recherche d'idées a échoué.</b> {errorMsg}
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
