import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import * as api from '../api';
import { EditRecipeModal } from '../components/EditRecipeModal';
import { ManualEditModal } from '../components/ManualEditModal';
import { Nutri } from '../components/Nutri';
import { RejectModal } from '../components/RejectModal';
import type { Member, RecipeDetail } from '../types';
import {
  DISH_TYPES,
  GRADE_COLOR,
  GRADE_WIDTH,
  SUITABILITY,
  asGrade,
  quantityColumn,
  memberTone,
  originLabel,
  photoFor,
} from '../ui';

const BATCH_HINT_ON = "L'algorithme cuisine en double : dîner + déjeuner du lendemain (restes).";
const BATCH_HINT_OFF =
  'Non conservable : un tup séparé (ex. salade) sera prévu pour le midi du lendemain.';

interface Props {
  recipeId: number;
  members: Member[];
  onBack: () => void;
  /** Navigation vers l'écran Adapter (qui mange + portions). */
  onAdapt: (title: string) => void;
}

function suitabilityChip(kind: 'ok' | 'warn' | 'bad', label: string) {
  const color = kind === 'ok' ? 'var(--ok)' : kind === 'warn' ? 'var(--warn)' : 'var(--bad)';
  return (
    <span className={`chip ${kind}`}>
      <span className="dot" style={{ background: color }} />
      {label}
    </span>
  );
}

export function RecipeScreen({ recipeId, members, onBack, onAdapt }: Props) {
  const [recipe, setRecipe] = useState<RecipeDetail | null>(null);
  const [error, setError] = useState(false);
  const [tipDraft, setTipDraft] = useState('');
  const [uploading, setUploading] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [approving, setApproving] = useState(false);
  // Pipeline (notation + adaptations) en cours pour cette recette ? `genWatch`
  // relance le suivi après une action qui enfile un pipeline (approbation, édition).
  const [generating, setGenerating] = useState(false);
  const [genWatch, setGenWatch] = useState(0);
  const wasGenerating = useRef(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    setRecipe(null);
    setError(false);
    api
      .getRecipe(recipeId)
      .then((r) => {
        if (!cancelled) setRecipe(r);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [recipeId]);

  // Sonde la file de jobs : tant qu'un pipeline tourne pour cette recette, on
  // affiche l'indicateur ; dès qu'il s'achève, on retire la fiche fraîche
  // (badges par profil + notation santé). Poll léger, arrêté quand rien ne tourne.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    wasGenerating.current = false;
    const tick = async () => {
      let jobs;
      try {
        jobs = await api.listJobs();
      } catch {
        // Blip réseau : on ne fige pas l'indicateur — tant qu'on suivait un
        // pipeline, on retente au lieu de tuer la boucle (sinon un F5 s'imposerait).
        if (!cancelled && wasGenerating.current) timer = setTimeout(() => void tick(), 2500);
        return;
      }
      if (cancelled) return;
      const active = jobs.some(
        (j) => j.recipe_id === recipeId && (j.status === 'queued' || j.status === 'running'),
      );
      if (wasGenerating.current && !active) {
        api
          .getRecipe(recipeId)
          .then((r) => {
            if (!cancelled) setRecipe(r);
          })
          .catch(() => {});
      }
      wasGenerating.current = active;
      setGenerating(active);
      if (active) timer = setTimeout(() => void tick(), 2500);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [recipeId, genWatch]);

  const watchGeneration = () => setGenWatch((n) => n + 1);

  const back = (
    <div className="row" style={{ marginBottom: 14 }}>
      <button className="btn ghost" onClick={onBack}>
        ← Bibliothèque
      </button>
    </div>
  );

  if (error) {
    return (
      <section className="screen active" id="recette">
        {back}
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Impossible de charger la recette.</p>
        </div>
      </section>
    );
  }
  if (!recipe) {
    return (
      <section className="screen active" id="recette">
        {back}
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="faint">Chargement…</p>
        </div>
      </section>
    );
  }

  const thumb = photoFor(recipe.title, recipe.dish_type);
  const tp = DISH_TYPES[recipe.dish_type];
  const primaryPhoto = recipe.photos.find((p) => p.is_primary) ?? null;
  const headerUrl = primaryPhoto?.url ?? recipe.photo_url;
  const otherPhotos = recipe.photos.filter((p) => p.id !== (primaryPhoto?.id ?? -1));
  const grade = asGrade(recipe.equilibre);

  const refresh = () => api.getRecipe(recipeId).then(setRecipe).catch(() => {});

  // Approbation : la recette entre en bibliothèque, le pipeline notation +
  // adaptations démarre en arrière-plan (badges « à venir » en attendant).
  const approve = () => {
    setApproving(true);
    api
      .approveRecipe(recipe.id)
      .then((card) => {
        // Bandeau « proposition à relire » retiré aussitôt l'approbation réussie :
        // on ne dépend pas du refetch qui suit (badges + notation), qu'un service
        // worker pourrait servir périmé en prod (statut resté « proposed »).
        setRecipe((cur) => (cur ? { ...cur, status: card.status } : cur));
        refresh();
        watchGeneration();
      })
      .catch(() => {})
      .finally(() => setApproving(false));
  };

  // Verdict du foyer (appréciation subjective, indépendante de la note santé).
  const setHouseholdVerdict = (verdict: 'liked' | 'disliked') => {
    const prev = recipe.household_verdict;
    setRecipe({ ...recipe, household_verdict: verdict });
    api.patchRecipe(recipe.id, { household_verdict: verdict }).catch(() => {
      setRecipe((cur) => (cur ? { ...cur, household_verdict: prev } : cur));
    });
  };

  const toggleBatch = () => {
    const next = !recipe.batch_friendly;
    setRecipe({ ...recipe, batch_friendly: next });
    api.patchRecipe(recipe.id, { batch_friendly: next }).catch(() => {
      setRecipe((cur) => (cur ? { ...cur, batch_friendly: !next } : cur));
    });
  };

  const onPickFile = (file: File | null) => {
    if (!file) return;
    setUploading(true);
    api
      .uploadRecipePhoto(recipe.id, file)
      .then(refresh)
      .catch(() => {})
      .finally(() => {
        setUploading(false);
        if (fileRef.current) fileRef.current.value = '';
      });
  };

  const removePhoto = (photoId: number) => {
    api
      .deleteRecipePhoto(recipe.id, photoId)
      .then(refresh)
      .catch(() => {});
  };

  const addTip = () => {
    const content = tipDraft.trim();
    if (!content) return;
    api
      .addRecipeTip(recipe.id, content)
      .then((tip) => {
        setTipDraft('');
        setRecipe((cur) => (cur ? { ...cur, tips: [...cur.tips, tip] } : cur));
      })
      .catch(() => {});
  };

  const removeTip = (tipId: number) => {
    api
      .deleteRecipeTip(recipe.id, tipId)
      .then(() => {
        setRecipe((cur) =>
          cur ? { ...cur, tips: cur.tips.filter((t) => t.id !== tipId) } : cur,
        );
      })
      .catch(() => {});
  };

  // Ingrédients : groupes (group_label) rendus en sous-titres.
  const ingredientRows: ReactNode[] = [];
  let lastGroup: string | null = null;
  for (const ing of recipe.ingredients) {
    if (ing.group_label && ing.group_label !== lastGroup) {
      ingredientRows.push(
        <div
          key={`g-${ing.id}`}
          style={{
            fontSize: 11,
            fontWeight: 650,
            letterSpacing: '.07em',
            textTransform: 'uppercase',
            color: 'var(--ink-faint)',
            margin: '8px 0 2px',
          }}
        >
          {ing.group_label}
        </div>,
      );
    }
    lastGroup = ing.group_label;
    ingredientRows.push(
      <div className="row between" key={ing.id}>
        <span>
          {ing.original_label}
          {ing.optional && (
            <span
              className="chip neutral"
              style={{ padding: '1px 7px', fontSize: 11, marginLeft: 7 }}
            >
              optionnel
            </span>
          )}
        </span>
        <span className="faint tnum">{quantityColumn(ing.original_label, ing.quantity, ing.unit)}</span>
      </div>,
    );
  }

  const steps = [...recipe.steps].sort((a, b) => a.position - b.position);

  const metaBits = [
    recipe.prep_time_min != null ? `⏱ ${recipe.prep_time_min} min prépa` : null,
    recipe.cook_time_min != null ? `🔥 ${recipe.cook_time_min} min cuisson` : null,
    recipe.base_servings != null ? `🍽 ${recipe.base_servings} portions` : null,
  ].filter((s): s is string => s != null);

  return (
    <section className="screen active" id="recette">
      {back}
      {recipe.status === 'proposed' && (
        <div className="prop-review">
          <div className="pr-info">
            <span className="pr-text">
              ✨ <b>Proposition à relire.</b> Approuve-la pour l'ajouter à la bibliothèque.
            </span>
          </div>
          <div className="pr-actions">
            <button className="btn ok" disabled={approving} onClick={approve}>
              {approving ? '⏳ Approbation…' : '✓ Approuver'}
            </button>
            <button className="btn" onClick={() => setEditOpen(true)}>
              ✏️ Éditer
            </button>
            <button className="btn danger-ghost" onClick={() => setRejectOpen(true)}>
              Refuser
            </button>
          </div>
        </div>
      )}
      {recipe.status === 'rejected' && (
        <div className="prop-review">
          <div className="verdict-line bad">✕ Refusée · ne sera pas proposée à nouveau</div>
          {recipe.rejection_reason && (
            <p className="faint" style={{ fontSize: 12.5, flex: '1 1 100%', margin: 0 }}>
              Motif : {recipe.rejection_reason}
            </p>
          )}
        </div>
      )}
      <div
        className="grid"
        id="recetteGrid"
        style={{ gridTemplateColumns: '1.15fr .85fr', gap: 24 }}
      >
        <div className="stack" style={{ gap: 18 }}>
          <div className="card" style={{ overflow: 'hidden' }}>
            <div
              className="rphoto"
              style={{ height: 270, fontSize: 64, background: thumb.bg }}
            >
              {headerUrl ? <img src={headerUrl} alt="" /> : <span>{thumb.e}</span>}
              <label className="cam" style={{ cursor: 'pointer' }}>
                {uploading ? '⏳ envoi…' : '📷 ajouter une photo'}
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  hidden
                  onChange={(e) => onPickFile(e.target.files?.[0] ?? null)}
                />
              </label>
            </div>
            <div style={{ padding: 20 }}>
              <div className="eyebrow">
                {tp.single} · {originLabel(recipe.origin)}
              </div>
              <h1 style={{ fontSize: 29, marginBottom: 8 }}>{recipe.title}</h1>
              <div className="row wrap faint" style={{ gap: 16, fontSize: 13 }}>
                {metaBits.map((m) => (
                  <span key={m}>{m}</span>
                ))}
              </div>
              <div className="row wrap" style={{ gap: 8, marginTop: 14 }}>
                <button className="btn" onClick={() => setEditOpen(true)}>
                  ✏️ Modifier la fiche (via IA)
                </button>
                <button className="btn" onClick={() => setManualOpen(true)}>
                  📝 Modifier à la main
                </button>
              </div>

              {otherPhotos.length > 0 && (
                <div className="photo-strip">
                  {otherPhotos.map((p) => (
                    <span className="pthumb" key={p.id}>
                      <img src={p.url} alt={p.caption ?? ''} />
                      <button
                        className="px"
                        aria-label="Supprimer la photo"
                        title="Supprimer la photo"
                        onClick={() => removePhoto(p.id)}
                      >
                        ✕
                      </button>
                    </span>
                  ))}
                </div>
              )}

              <hr className="divider" style={{ margin: '16px 0' }} />
              <h3 style={{ fontSize: 16, marginBottom: 10 }}>Ingrédients</h3>
              <div className="stack" style={{ gap: 6, fontSize: 14 }}>
                {ingredientRows.length > 0 ? (
                  ingredientRows
                ) : (
                  <p className="faint" style={{ fontSize: 13 }}>
                    Aucun ingrédient renseigné.
                  </p>
                )}
              </div>

              <hr className="divider" style={{ margin: '16px 0' }} />
              <h3 style={{ fontSize: 16, marginBottom: 10 }}>Préparation</h3>
              {steps.length > 0 ? (
                <ol className="steps-list">
                  {steps.map((s) => (
                    <li key={s.id}>
                      <div>
                        {s.instruction}
                        {s.safety_alert && <div className="step-alert">{s.safety_alert}</div>}
                      </div>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="faint" style={{ fontSize: 13 }}>
                  Aucune étape renseignée.
                </p>
              )}
            </div>
          </div>

          <div className="card" style={{ padding: 18 }}>
            <h3 style={{ fontSize: 15, marginBottom: 6 }}>💡 Astuces du foyer</h3>
            <p className="faint" style={{ fontSize: 12.5, marginBottom: 12 }}>
              Les initiatives prises en cuisinant — notées après coup pour la prochaine fois.
            </p>
            <div className="stack" style={{ gap: 8 }}>
              {recipe.tips.length > 0 ? (
                recipe.tips.map((t) => (
                  <div className="tip" key={t.id}>
                    <span className="ti">💡</span>
                    <span className="tx">{t.content}</span>
                    <button className="del" title="Retirer" onClick={() => removeTip(t.id)}>
                      ✕
                    </button>
                  </div>
                ))
              ) : (
                <p className="faint" style={{ fontSize: 12.5 }}>
                  Aucune astuce pour l'instant — ajoute la tienne après avoir cuisiné.
                </p>
              )}
            </div>
            <div className="free-input" style={{ marginTop: 12 }}>
              <input
                className="free-comment"
                placeholder="Ex. J'ai ajouté une pointe de muscade…"
                value={tipDraft}
                onChange={(e) => setTipDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    addTip();
                  }
                }}
              />
              <button className="btn primary free-validate" onClick={addTip}>
                Ajouter
              </button>
            </div>
          </div>
        </div>

        <div className="stack" style={{ gap: 18 }}>
          {generating && (
            <div className="card gen-state" style={{ padding: '14px 16px' }} aria-live="polite">
              <div className="spinner" />
              <div>
                <div style={{ fontWeight: 650 }}>✨ Génération en cours…</div>
                <div className="faint" style={{ fontSize: 12.5, marginTop: 2 }}>
                  Notation santé et variations par profil
                </div>
              </div>
            </div>
          )}
          <div className="card" style={{ padding: 18 }}>
            <h3 style={{ fontSize: 15, marginBottom: 12 }}>Pour qui ça marche ?</h3>
            <div className="stack" style={{ gap: 10 }}>
              {members.length === 0 && (
                <p className="faint" style={{ fontSize: 12.5 }}>
                  Aucun membre dans le foyer pour l'instant.
                </p>
              )}
              {members.map((m, idx) => {
                const badge = recipe.badges.find((b) => b.member_id === m.id);
                const tone = memberTone(idx);
                return (
                  <div className="row between" key={m.id}>
                    <span className={`chip ${tone.cls}`}>{m.name}</span>
                    {badge ? (
                      suitabilityChip(
                        SUITABILITY[badge.suitability].chip as 'ok' | 'warn' | 'bad',
                        SUITABILITY[badge.suitability].label,
                      )
                    ) : (
                      <span className="chip neutral">à venir</span>
                    )}
                  </div>
                );
              })}
            </div>
            <button
              className="btn primary"
              style={{ width: '100%', justifyContent: 'center', marginTop: 14 }}
              onClick={() => onAdapt(recipe.title)}
            >
              👨‍🍳 Passer en cuisine
            </button>
          </div>

          <div className="card" style={{ padding: 18 }}>
            <div className="row between" style={{ marginBottom: 14 }}>
              <h3 style={{ fontSize: 15 }}>Notation santé</h3>
              {grade && <Nutri grade={grade} title="Équilibre global" />}
            </div>
            {recipe.ratings.length > 0 ? (
              <div className="crit-list">
                {recipe.ratings.map((r) => {
                  const g = asGrade(r.value);
                  return (
                    <div className="crit" key={r.criterion_key} title={r.justification ?? undefined}>
                      <div className="k">{r.criterion_label}</div>
                      <div className="row" style={{ gap: 9 }}>
                        {g ? (
                          <>
                            <div className="bar">
                              <i
                                style={{
                                  width: `${GRADE_WIDTH[g]}%`,
                                  background: GRADE_COLOR[g],
                                }}
                              />
                            </div>
                            <span
                              style={{
                                fontWeight: 800,
                                color: GRADE_COLOR[g],
                                width: 14,
                                textAlign: 'center',
                              }}
                            >
                              {g.toUpperCase()}
                            </span>
                          </>
                        ) : (
                          <span className="faint tnum">{r.value}</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="faint" style={{ fontSize: 12.5 }}>
                {generating ? 'Notation en cours…' : 'Notation à venir.'}
              </p>
            )}
          </div>

          <div className="card" style={{ padding: 18 }}>
            <div className="row between" style={{ marginBottom: 6 }}>
              <h3 style={{ fontSize: 15 }}>Verdict du foyer</h3>
              <span className="chip neutral" style={{ fontSize: 11 }}>
                appréciation
              </span>
            </div>
            <p className="faint" style={{ fontSize: 12.5, marginBottom: 12 }}>
              Après l'avoir cuisinée : l'avez-vous aimée ? (indépendant de la note santé — c'est
              ce qui décide de la garder au planning.)
            </p>
            <div className="verdict-btns">
              <button
                className={`btn vbtn${recipe.household_verdict === 'liked' ? ' sel-ok' : ''}`}
                onClick={() => setHouseholdVerdict('liked')}
              >
                👍 On a adoré
              </button>
              <button
                className={`btn vbtn${recipe.household_verdict === 'disliked' ? ' sel-bad' : ''}`}
                onClick={() => setHouseholdVerdict('disliked')}
              >
                👎 Pas pour nous
              </button>
            </div>
            {recipe.household_verdict === 'liked' && (
              <div className="verdict-line ok" style={{ marginTop: 10 }}>
                👍 On garde ! Popote la remettra volontiers au planning.
              </div>
            )}
            {recipe.household_verdict === 'disliked' && (
              <div className="verdict-line bad" style={{ marginTop: 10 }}>
                👎 Exclue du planning — Popote ne la proposera plus (elle reste dans l'historique).
              </div>
            )}
          </div>

          <div className="toggle-box">
            <div>
              <div className="tt">🍱 Préparable soir + midi</div>
              <div className="th">{recipe.batch_friendly ? BATCH_HINT_ON : BATCH_HINT_OFF}</div>
            </div>
            <label className="switch" title="Basculer">
              <input type="checkbox" checked={recipe.batch_friendly} onChange={toggleBatch} />
              <span className="track" />
            </label>
          </div>
        </div>
      </div>

      {editOpen && (
        <EditRecipeModal
          recipeId={recipe.id}
          onClose={() => setEditOpen(false)}
          onUpdated={() => {
            refresh();
            watchGeneration();
          }}
        />
      )}
      {manualOpen && (
        <ManualEditModal
          recipe={recipe}
          onClose={() => setManualOpen(false)}
          onUpdated={() => {
            refresh();
            watchGeneration();
          }}
        />
      )}
      {rejectOpen && (
        <RejectModal
          recipeId={recipe.id}
          onClose={() => setRejectOpen(false)}
          onRejected={() => {
            // Idem approbation : on bascule le bandeau tout de suite, le refetch
            // ne fait que récupérer le motif de refus.
            setRecipe((cur) => (cur ? { ...cur, status: 'rejected' } : cur));
            refresh();
          }}
        />
      )}
    </section>
  );
}
