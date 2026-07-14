import { useEffect, useRef, useState } from 'react';

import * as api from '../api';
import { Modal } from './Modal';

const PLAN_HINTS = [
  '🐟 Plus de poisson',
  '🌱 Semaine végé',
  '⏱ Rapide en semaine',
  '🍱 Priorité batch / restes',
  '🌡 Prioriser le potager',
  '💰 Économique',
];

/** Cadence de suivi du job de fond — la planification dure ~1-2 min. */
const POLL_MS = 5000;

type Phase = 'form' | 'loading' | 'done' | 'error';

/** Dernière ligne utile d'une erreur de job (traceback in-process) pour un
    message lisible plutôt que la stack entière. */
function lastLine(text: string): string {
  const lines = text.trim().split('\n');
  return lines[lines.length - 1]?.trim() || text.trim();
}

interface Props {
  /** Le lundi de la semaine à planifier (ISO). */
  startDate: string;
  /** Libellé de plage affiché (« 21 – 27 juil. »). */
  rangeLabel: string;
  /** `create` : semaine vierge. `regenerate` : remplace un plan existant. */
  mode: 'create' | 'regenerate';
  onClose: () => void;
  /** Le plan est prêt côté serveur : la semaine doit se recharger. */
  onDone: () => void;
}

/** Popin « ✨ Planifier / ↻ Régénérer la semaine » : orientation libre
    optionnelle → planification en job de fond, suivie jusqu'à done/failed. */
export function GeneratePlanModal({ startDate, rangeLabel, mode, onClose, onDone }: Props) {
  const [orientation, setOrientation] = useState('');
  const [phase, setPhase] = useState<Phase>('form');
  const [errorMsg, setErrorMsg] = useState('');
  const orientationRef = useRef<HTMLTextAreaElement>(null);
  const pollRef = useRef<number | null>(null);

  const isRegen = mode === 'regenerate';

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
            fail('Le suivi de la planification a été perdu — réessaie.');
            return;
          }
          if (job.status === 'done') {
            stopPolling();
            onDone();
            setPhase('done');
          } else if (job.status === 'failed') {
            fail(
              lastLine(job.errors[job.errors.length - 1] ?? '') ||
                'La planification a échoué.',
            );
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
      .generatePlan({
        start_date: startDate,
        orientation: orientation.trim() || undefined,
        force: isRegen,
      })
      .then((res) => watchJob(res.job_id))
      .catch((err: unknown) => {
        fail(err instanceof Error ? err.message : 'La planification a échoué.');
      });
  };

  return (
    <Modal
      title={isRegen ? 'Régénérer la semaine' : 'Planifier la semaine'}
      onClose={onClose}
      maxWidth={520}
    >
      {phase === 'form' && (
        <>
          <p className="hint">
            Popote compose la semaine du <b>{rangeLabel}</b> à partir des <b>profils du foyer</b>,
            du <b>potager &amp; des stocks</b>, de la <b>saisonnalité</b> et de l'historique — un
            dîner par jour, les restes le midi. Oriente la planification si tu veux (optionnel).
          </p>
          {isRegen && (
            <div className="callout info">
              <span className="i">↻</span>
              <div>
                Cette semaine est déjà planifiée : la régénérer <b>remplace</b> son planning
                actuel, y compris les retouches faites à la main.
              </div>
            </div>
          )}
          <div className="reasons">
            {PLAN_HINTS.map((h) => (
              <button type="button" className="reason-chip" key={h} onClick={() => appendHint(h)}>
                {h}
              </button>
            ))}
          </div>
          <div className="field">
            <label htmlFor="planInput">
              Une orientation pour cette semaine ? <span className="opt">— optionnel</span>
            </label>
            <textarea
              id="planInput"
              ref={orientationRef}
              className="free-comment addbrief"
              placeholder="Ex. Semaine légère, on rentre tard mardi et jeudi. Utiliser les courgettes du jardin. Un plat qui plaît aux enfants le mercredi."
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
              {isRegen ? '↻ Régénérer' : '✨ Planifier'}
            </button>
          </div>
        </>
      )}

      {phase === 'loading' && (
        <div className="gen-state">
          <div className="spinner" />
          <div>
            <div style={{ fontWeight: 650 }}>✨ Popote compose la semaine…</div>
            <div className="faint" style={{ fontSize: 12.5, marginTop: 3 }}>
              Préfiltre des plats réalisables · variété &amp; équilibre · anti-gaspi (potager &amp;
              stocks)
            </div>
          </div>
        </div>
      )}

      {phase === 'done' && (
        <>
          <div className="callout info">
            <span className="i">✓</span>
            <div>
              <b>Semaine prête.</b> Le planning du {rangeLabel} est composé — à toi de le retoucher
              (modifier un repas, libérer un soir) si besoin.
            </div>
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
            <button className="btn primary" onClick={onClose}>
              Voir la semaine
            </button>
          </div>
        </>
      )}

      {phase === 'error' && (
        <>
          <div className="callout error">
            <span className="i">⚠️</span>
            <div>
              <b>La planification a échoué.</b> {errorMsg}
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
