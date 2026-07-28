import { useEffect, useRef, useState } from 'react';
import type { CSSProperties } from 'react';

import * as api from '../api';
import { useDebouncedValue } from '../hooks';
import type {
  AdaptResolution,
  AdaptSubstitution,
  Member,
  NomenclatureItem,
  SubstitutionCategory,
} from '../types';
import { memberTone, plural } from '../ui';

interface Props {
  recipeId: number;
  title: string;
  members: Member[];
  /** Liste des membres chargée (une liste vide est alors un foyer sans membre). */
  membersReady: boolean;
  /** Sélection à restaurer (retour depuis le mode cuisine) ; `memberIds` peut être vide. */
  initial?: { memberIds: number[]; servings: number };
  onBack: () => void;
  onCook: (resolution: AdaptResolution) => void;
}

const CATEGORY_ICON: Record<SubstitutionCategory, string> = {
  safety: '⚠',
  nutrition: '🌿',
  taste: '🍽',
  availability: '🧺',
};

const LABEL_STYLE: CSSProperties = {
  fontSize: 11,
  letterSpacing: '.08em',
  textTransform: 'uppercase',
  fontWeight: 650,
  marginBottom: 8,
};

/** Couleur du tag « source » : tone du membre, brand pour le foyer. */
function sourceColor(source: string, members: Member[]): string {
  const idx = members.findIndex((m) => m.name === source);
  if (idx >= 0) return memberTone(idx).cls === 'm-a' ? 'var(--member-a)' : 'var(--member-b)';
  if (source === 'foyer') return 'var(--brand)';
  return 'var(--ink-soft)';
}

/** Une substitution : repliée par défaut, la raison complète s'affiche au clic. */
function SubRow({ sub, members }: { sub: AdaptSubstitution; members: Member[] }) {
  const [open, setOpen] = useState(false);
  const from = sub.from_label && sub.from_label !== '—' ? sub.from_label : null;
  const toggle = () => setOpen((o) => !o);
  return (
    <div
      className="subrow"
      role="button"
      tabIndex={0}
      aria-expanded={open}
      onClick={toggle}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          toggle();
        }
      }}
    >
      <div className={`ic ${sub.category}`}>{CATEGORY_ICON[sub.category] ?? '🍽'}</div>
      <div>
        <div className="change">
          {from && (
            <>
              <span className="from">{from}</span>
              {' → '}
            </>
          )}
          <span className="to">{sub.to_label}</span>
        </div>
        <div className="why">
          {sub.category === 'safety' ? (
            <span className="tag" style={{ color: 'var(--bad)' }}>
              Sécurité
            </span>
          ) : (
            sub.sources.map((s, i) => (
              <span key={s}>
                {i > 0 && <span className="faint"> · </span>}
                <span className="tag" style={{ color: sourceColor(s, members) }}>
                  {s}
                </span>
              </span>
            ))
          )}
          <span className="faint" aria-hidden="true">
            {open ? '▴' : '▾'}
          </span>
        </div>
        {open && <div className="reason">{sub.reason}</div>}
      </div>
    </div>
  );
}

export function AdapterScreen({
  recipeId,
  title,
  members,
  membersReady,
  initial,
  onBack,
  onCook,
}: Props) {
  const [present, setPresent] = useState<number[]>(
    () => initial?.memberIds ?? members.map((m) => m.id),
  );
  const [servings, setServings] = useState(initial?.servings ?? 2);
  const [res, setRes] = useState<AdaptResolution | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [states, setStates] = useState<NomenclatureItem[]>([]);
  const touched = useRef(initial != null);

  // Les membres peuvent arriver après le montage : tant que l'utilisateur n'a
  // rien touché, la sélection par défaut reste « tout le monde ».
  useEffect(() => {
    if (!touched.current) setPresent(members.map((m) => m.id));
  }, [members]);

  // Libellés d'états réels (croisés avec state_ids) — rien si indisponibles.
  useEffect(() => {
    api
      .getNomenclatures()
      .then((n) => setStates(n.states))
      .catch(() => {});
  }, []);

  // À chaque changement (membres cochés, portions) → résolution, débouncée.
  // `null` tant que la liste des membres n'est pas arrivée : la sélection par
  // défaut n'est pas encore la bonne (sauf sélection explicite de l'utilisateur).
  const key = useDebouncedValue(
    membersReady || touched.current
      ? `${[...present].sort((a, b) => a - b).join(',')}|${servings}`
      : null,
    250,
  );
  useEffect(() => {
    if (key == null) return;
    const [ids = '', sv = ''] = key.split('|');
    let cancelled = false;
    setLoading(true);
    setError(false);
    api
      .adaptRecipe(recipeId, ids ? ids.split(',').map(Number) : [], Number(sv))
      .then((r) => {
        if (!cancelled) setRes(r);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [key, recipeId]);

  const togglePresent = (id: number) => {
    touched.current = true;
    setPresent((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  };

  const stateLine = (m: Member) =>
    m.state_ids
      .map((id) => states.find((s) => s.id === id)?.label)
      .filter((l): l is string => Boolean(l))
      .join(' · ');

  const nobody = present.length === 0;
  const missingNames =
    res?.missing_members
      .map((id) => members.find((m) => m.id === id)?.name)
      .filter((n): n is string => Boolean(n)) ?? [];
  const refusalNames = res?.refusals.map((r) => r.name).join(', ') ?? '';
  const allGood =
    res != null &&
    res.ok &&
    res.member_verdicts.length > 0 &&
    res.member_verdicts.every((v) => v.suitability === 'ok' || v.suitability === 'adaptable');
  // Personne de coché est un choix valide : on cuisine la recette d'origine.
  const canCook = res != null && res.ok && !loading && !error;

  return (
    <section className="screen active" id="adapter">
      <div className="row" style={{ marginBottom: 14 }}>
        <button className="btn ghost" onClick={onBack}>
          ← Recette
        </button>
      </div>
      <div className="screen-head" style={{ marginBottom: 16 }}>
        <div>
          <div className="eyebrow">✨ Adaptation · une recette, tout le foyer</div>
          <h1>{res?.title ?? title}</h1>
          <p className="sub">
            Coche qui mange ce soir — ou personne pour cuisiner la recette d’origine. Popote adapte
            la recette, trace chaque changement, et un contrôle de sécurité valide le résultat.
          </p>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="adapt-head">
          <div>
            <div className="faint" style={LABEL_STYLE}>
              Qui mange ce soir ?
            </div>
            <div className="who">
              {members.map((m, idx) => {
                const tone = memberTone(idx);
                const st = stateLine(m);
                return (
                  <button
                    key={m.id}
                    className={`person ${tone.cls}`}
                    aria-pressed={present.includes(m.id)}
                    onClick={() => togglePresent(m.id)}
                  >
                    <span className={`av ${tone.cls}`}>
                      {(m.name.trim().charAt(0) || '?').toUpperCase()}
                    </span>
                    <span>
                      <span className="nm">{m.name}</span>
                      {st && (
                        <>
                          <br />
                          <span className="st">{st}</span>
                        </>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="portions">
            {loading && (
              <span
                className="spinner"
                style={{ width: 16, height: 16, borderWidth: 2, marginRight: 6 }}
                aria-label="Adaptation en cours"
              />
            )}
            {res != null && res.base_servings != null && (
              <>
                <span className="faint" style={{ fontSize: 12, marginRight: 4 }}>
                  Portions
                </span>
                <button aria-label="Moins" onClick={() => setServings((s) => Math.max(1, s - 1))}>
                  −
                </button>
                <span className="val">{servings}</span>
                <button aria-label="Plus" onClick={() => setServings((s) => Math.min(8, s + 1))}>
                  +
                </button>
              </>
            )}
          </div>
        </div>
        <hr className="divider" />

        <div className="subs">
          {res?.substitutions.map((sub, i) => (
            <SubRow key={`${sub.to_label}-${i}`} sub={sub} members={members} />
          ))}
          {res != null && res.substitutions.length === 0 && (
            <p className="faint" style={{ padding: '14px 18px', fontSize: 13 }}>
              {nobody
                ? 'Personne de coché — recette d’origine, aucune substitution.'
                : 'Aucune substitution nécessaire — la recette convient telle quelle.'}
            </p>
          )}
          {res == null && !error && (
            <p className="faint" style={{ padding: '14px 18px', fontSize: 13 }}>
              Adaptation…
            </p>
          )}
        </div>

        {res != null && res.warnings.length > 0 && (
          <div className="adapt-warnings">
            {res.warnings.map((w) => (
              <div className="wline" key={w}>
                ⚠ {w}
              </div>
            ))}
          </div>
        )}

        {(error || missingNames.length > 0 || (res != null && !res.ok)) && (
          <div className="stack" style={{ padding: '14px 18px 4px', gap: 10 }}>
            {error && (
              <div className="callout error">
                <span className="i">⚠</span>
                <span>Impossible de calculer l'adaptation — réessaie dans un instant.</span>
              </div>
            )}
            {missingNames.length > 0 && (
              <div className="callout warn">
                <span className="i">⏳</span>
                <span>
                  Les adaptations de {missingNames.join(' et ')} n'ont pas encore été générées
                  (notation en cours).
                </span>
              </div>
            )}
            {res != null && !res.ok && (
              <div className="callout error">
                <span className="i">⛔</span>
                <div>
                  <b>
                    Popote ne sait pas rendre cette recette sûre pour {refusalNames} — pas de
                    bricolage.
                  </b>
                  {res.refusals.map(
                    (r) =>
                      r.justification && (
                        <p key={r.member_id} style={{ marginTop: 4 }}>
                          {r.name} : {r.justification}
                        </p>
                      ),
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="result">
          <div>
            <div className="faint" style={LABEL_STYLE}>
              Résultat
            </div>
            <div className="adeq-row">
              {res != null && nobody ? (
                <span className="chip neutral">Sans adaptation · recette d’origine</span>
              ) : res == null ? (
                <span className="chip neutral">…</span>
              ) : (
                <>
                  {res.member_verdicts.map((v) => {
                    if (v.suitability === 'ok' || v.suitability === 'adaptable')
                      return (
                        <span className="chip ok" key={v.member_id}>
                          <span className="dot" style={{ background: 'var(--ok)' }} />
                          {v.name} · {v.suitability === 'ok' ? 'conforme' : 'adapté(e)'}
                        </span>
                      );
                    if (v.suitability === 'not_ok')
                      return (
                        <span className="chip bad" key={v.member_id}>
                          <span className="dot" style={{ background: 'var(--bad)' }} />
                          {v.name} · à éviter
                        </span>
                      );
                    return (
                      <span className="chip neutral" key={v.member_id}>
                        {v.name} · à générer
                      </span>
                    );
                  })}
                  {allGood && (
                    <span className="chip ok">
                      <span className="dot" style={{ background: 'var(--ok)' }} />
                      👪 Marche pour le foyer
                    </span>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="row" style={{ gap: 10, marginTop: 22 }}>
        <button className="btn ok" disabled={!canCook} onClick={() => res && onCook(res)}>
          👨‍🍳 Passer en cuisine
        </button>
        {res != null && res.servings > 0 && res.base_servings != null && (
          <span className="faint" style={{ fontSize: 12.5 }}>
            Quantités ajustées : {plural(res.servings, 'portion')} (recette de base :{' '}
            {res.base_servings})
          </span>
        )}
      </div>
    </section>
  );
}
