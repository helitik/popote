import { useEffect, useState } from 'react';

import * as api from '../api';
import { GenerateIdeasModal } from '../components/GenerateIdeasModal';
import { RejectModal } from '../components/RejectModal';
import type { IdeaCard, Member } from '../types';
import { DISH_TYPES, memberTone, originLabel, photoFor } from '../ui';

/** Décision prise pendant la session : la carte reste affichée avec son verdict
    (comme la maquette) — au prochain chargement, les tranchées disparaissent. */
type Decision = 'approved' | 'rejected';

interface Props {
  active: boolean;
  members: Member[];
  onOpenRecipe: (id: number) => void;
  /** Remonte le nombre d'idées en attente (pastille de l'onglet). */
  onCountChange: (count: number) => void;
}

export function IdeasScreen({ active, members, onOpenRecipe, onCountChange }: Props) {
  const [ideas, setIdeas] = useState<IdeaCard[]>([]);
  const [decisions, setDecisions] = useState<Record<number, Decision>>({});
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(false);
  const [rejectId, setRejectId] = useState<number | null>(null);
  const [genOpen, setGenOpen] = useState(false);
  // Incrémenté quand une fournée d'idées vient d'aboutir : force un rechargement.
  const [reloadKey, setReloadKey] = useState(0);

  // Rechargé à chaque retour sur l'onglet : un brief abandonné en cours de
  // route ou une décision prise depuis la fiche doivent s'y refléter.
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    api
      .listIdeas()
      .then((items) => {
        if (cancelled) return;
        setIdeas(items);
        setDecisions({});
        setError(false);
        setLoaded(true);
      })
      .catch(() => {
        if (!cancelled) {
          setError(true);
          setLoaded(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [active, reloadKey]);

  const approve = (id: number) => {
    api
      .approveRecipe(id)
      .then(() => setDecisions((d) => ({ ...d, [id]: 'approved' })))
      .catch(() => {});
  };

  const pending = ideas.filter((i) => decisions[i.id] == null);

  // La pastille de l'onglet suit les décisions de la session et les fournées.
  const pendingCount = pending.length;
  useEffect(() => {
    if (loaded && !error) onCountChange(pendingCount);
  }, [loaded, error, pendingCount, onCountChange]);

  return (
    <section className={active ? 'screen active' : 'screen'} id="idees">
      <div className="screen-head">
        <div>
          <div className="eyebrow">✨ Propositions · à valider</div>
          <h1>De nouvelles idées à approuver</h1>
          <p className="sub">
            Popote propose, vous décidez : les fiches créées par brief et les idées piochées par
            Popote attendent ici votre relecture — chaque candidate IA est déjà jugée par profil.
          </p>
        </div>
        <button className="btn" onClick={() => setGenOpen(true)}>
          ✨ Demander d'autres idées
        </button>
      </div>

      {error && (
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Impossible de charger les propositions pour le moment.</p>
        </div>
      )}
      {!error && loaded && ideas.length === 0 && (
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">
            Rien à relire — tout est tranché. Les fiches créées par brief et les idées de Popote
            apparaissent ici tant qu'elles ne sont pas approuvées.
          </p>
        </div>
      )}
      {!error && ideas.length > 0 && (
        <div className="grid g-3">
          {ideas.map((idea) => {
            const thumb = photoFor(idea.title, idea.dish_type);
            const tp = DISH_TYPES[idea.dish_type];
            const decision = decisions[idea.id];
            const isAi = idea.origin === 'ai_suggested';
            return (
              <div
                className={`card rcard${decision === 'approved' ? ' approved' : ''}${
                  decision === 'rejected' ? ' refused' : ''
                }`}
                key={idea.id}
              >
                <div className="rphoto" style={{ background: thumb.bg }}>
                  {thumb.e}
                  <span className="rtype">
                    {tp.icon} {tp.single}
                  </span>
                </div>
                <div className="rbody">
                  <h3>{idea.title}</h3>
                  <div className="adeq-row">
                    <span className="chip brand" style={{ fontSize: 11, padding: '2px 8px' }}>
                      {isAi ? '✨ Proposition IA' : originLabel(idea.origin)}
                    </span>
                    {isAi &&
                      idea.suitable_for.map((memberId) => {
                        const idx = members.findIndex((m) => m.id === memberId);
                        if (idx < 0) return null;
                        return (
                          <span
                            className={`chip ${memberTone(idx).cls}`}
                            style={{ fontSize: 11, padding: '2px 8px' }}
                            key={memberId}
                          >
                            {members[idx].name}
                          </span>
                        );
                      })}
                  </div>
                  {isAi && idea.why && <div className="prop-why">✨ {idea.why}</div>}
                  {isAi && idea.caveats.length > 0 && (
                    <div className="stack" style={{ gap: 3 }}>
                      {idea.caveats.map((caveat, i) => (
                        <div className="faint" style={{ fontSize: 12 }} key={i}>
                          ⚠ {caveat}
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="prop-actions row" style={{ gap: 8, marginTop: 'auto' }}>
                    {decision === 'approved' && (
                      <div className="verdict-line ok" style={{ flex: 1 }}>
                        ✓ Approuvée · ajoutée à la bibliothèque
                      </div>
                    )}
                    {decision === 'rejected' && (
                      <div className="verdict-line bad" style={{ flex: 1 }}>
                        ✕ Refusée · ne sera pas proposée à nouveau
                      </div>
                    )}
                    {decision == null && (
                      <>
                        <button
                          className="btn ok"
                          style={{ flex: 1, justifyContent: 'center' }}
                          onClick={() => approve(idea.id)}
                        >
                          ✓ Approuver
                        </button>
                        <button className="btn danger-ghost" onClick={() => setRejectId(idea.id)}>
                          Refuser
                        </button>
                        <button
                          className="btn"
                          style={{ flexBasis: '100%', justifyContent: 'center' }}
                          onClick={() => onOpenRecipe(idea.id)}
                        >
                          Voir la fiche →
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
      {!error && loaded && ideas.length > 0 && pending.length === 0 && (
        <p className="faint" style={{ marginTop: 14, fontSize: 13 }}>
          Tout est tranché pour cette fois.
        </p>
      )}

      {rejectId != null && (
        <RejectModal
          recipeId={rejectId}
          onClose={() => setRejectId(null)}
          onRejected={() => setDecisions((d) => ({ ...d, [rejectId]: 'rejected' }))}
        />
      )}
      {genOpen && (
        <GenerateIdeasModal
          onClose={() => setGenOpen(false)}
          onReady={() => setReloadKey((k) => k + 1)}
        />
      )}
    </section>
  );
}
