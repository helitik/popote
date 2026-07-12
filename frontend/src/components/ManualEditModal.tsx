import { useState } from 'react';

import * as api from '../api';
import type { DishType, RecipeDetail, RecipeManualEdit } from '../types';
import { DISH_TYPES, DISH_TYPE_ORDER } from '../ui';
import { Modal } from './Modal';

const UNITS: [string, string][] = [
  ['none', '—'],
  ['g', 'g'],
  ['kg', 'kg'],
  ['ml', 'ml'],
  ['cl', 'cl'],
  ['l', 'l'],
  ['piece', 'pièce(s)'],
  ['tsp', 'c. à café'],
  ['tbsp', 'c. à soupe'],
  ['pinch', 'pincée(s)'],
  ['clove', 'gousse(s)'],
  ['bunch', 'botte(s)'],
  ['packet', 'sachet/boîte'],
  ['slice', 'tranche(s)'],
  ['glass', 'verre(s)'],
];

const DIFFICULTIES: [string, string][] = [
  ['', '—'],
  ['easy', 'Facile'],
  ['medium', 'Moyen'],
  ['hard', 'Difficile'],
];

/** Lignes éditables : les champs non exposés par le formulaire (canonical_name,
    group_label, technique…) sont transportés tels quels pour ne rien perdre. */
interface IngRow {
  label: string;
  qty: string;
  unit: string;
  optional: boolean;
  canonical: string | null;
  group: string | null;
}

interface StepRow {
  instruction: string;
  duration: number | null;
  technique: string | null;
  safety: string | null;
}

function toInt(s: string): number | null {
  const n = parseInt(s, 10);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

function toQty(s: string): number | null {
  const n = parseFloat(s.replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
}

interface Props {
  recipe: RecipeDetail;
  onClose: () => void;
  /** La fiche a été remplacée côté serveur : l'écran recette doit se recharger. */
  onUpdated: () => void;
}

export function ManualEditModal({ recipe, onClose, onUpdated }: Props) {
  const [title, setTitle] = useState(recipe.title);
  const [description, setDescription] = useState(recipe.description ?? '');
  const [dishType, setDishType] = useState<DishType>(recipe.dish_type);
  const [difficulty, setDifficulty] = useState(recipe.difficulty ?? '');
  const [servings, setServings] = useState(recipe.base_servings?.toString() ?? '');
  const [prep, setPrep] = useState(recipe.prep_time_min?.toString() ?? '');
  const [cook, setCook] = useState(recipe.cook_time_min?.toString() ?? '');
  const [tagsText, setTagsText] = useState(recipe.tags.join(', '));
  const [equipText, setEquipText] = useState(recipe.equipments.join(', '));
  const [ings, setIngs] = useState<IngRow[]>(
    recipe.ingredients.map((i) => ({
      label: i.original_label,
      qty: i.quantity != null ? String(i.quantity).replace('.', ',') : '',
      unit: i.unit,
      optional: i.optional,
      canonical: i.canonical_name,
      group: i.group_label,
    })),
  );
  const [steps, setSteps] = useState<StepRow[]>(
    [...recipe.steps]
      .sort((a, b) => a.position - b.position)
      .map((s) => ({
        instruction: s.instruction,
        duration: s.duration_min,
        technique: s.technique,
        safety: s.safety_alert,
      })),
  );
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const patchIng = (idx: number, patch: Partial<IngRow>) => {
    setIngs((cur) => cur.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };
  const patchStep = (idx: number, patch: Partial<StepRow>) => {
    setSteps((cur) => cur.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const save = () => {
    const payload: RecipeManualEdit = {
      title: title.trim(),
      description: description.trim() || null,
      dish_type: dishType,
      base_servings: toInt(servings),
      prep_time_min: toInt(prep),
      cook_time_min: toInt(cook),
      difficulty: difficulty || null,
      batch_friendly: recipe.batch_friendly,
      equipments: equipText.split(',').map((s) => s.trim()).filter(Boolean),
      ingredients: ings
        .filter((r) => r.label.trim())
        .map((r) => ({
          original_label: r.label.trim(),
          // Ligne ajoutée à la main : le libellé fait office de nom normalisé.
          canonical_name: r.canonical ?? r.label.trim().toLowerCase(),
          quantity: toQty(r.qty),
          unit: r.unit,
          optional: r.optional,
          group_label: r.group,
        })),
      steps: steps
        .filter((r) => r.instruction.trim())
        .map((r, idx) => ({
          position: idx + 1,
          instruction: r.instruction.trim(),
          duration_min: r.duration,
          technique: r.technique,
          safety_alert: r.safety,
        })),
      tags: tagsText.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean),
    };
    setSaving(true);
    setErrorMsg('');
    api
      .updateRecipeManual(recipe.id, payload)
      .then(() => {
        onUpdated();
        onClose();
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : "L'enregistrement a échoué.");
        setSaving(false);
      });
  };

  return (
    <Modal title="Modifier la fiche à la main" onClose={onClose} maxWidth={640}>
      <p className="hint">
        Corrige directement les champs de la <b>fiche de la recette</b> — sans passer par
        Popote. {recipe.status === 'approved'
          ? 'La notation santé et les jugements par profil seront recalculés en arrière-plan.'
          : 'La fiche reste une proposition à approuver ensuite.'}
      </p>

      <div className="stack" style={{ gap: 14 }}>
        <div className="field">
          <label>Titre</label>
          <input
            className="free-comment"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </div>

        <div className="field">
          <label>
            Description <span className="opt">(optionnel)</span>
          </label>
          <textarea
            className="free-comment"
            style={{ minHeight: 54, resize: 'vertical', lineHeight: 1.5 }}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="row wrap" style={{ gap: 10 }}>
          <div className="field" style={{ flex: '1 1 120px' }}>
            <label>Type de plat</label>
            <select
              className="prof-select"
              value={dishType}
              onChange={(e) => setDishType(e.target.value as DishType)}
            >
              {DISH_TYPE_ORDER.map((t) => (
                <option key={t} value={t}>
                  {DISH_TYPES[t].single}
                </option>
              ))}
            </select>
          </div>
          <div className="field" style={{ flex: '1 1 110px' }}>
            <label>Difficulté</label>
            <select
              className="prof-select"
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value)}
            >
              {DIFFICULTIES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </div>
          <div className="field" style={{ flex: '1 1 80px' }}>
            <label>Portions</label>
            <input
              className="free-comment"
              type="number"
              min={1}
              value={servings}
              onChange={(e) => setServings(e.target.value)}
            />
          </div>
          <div className="field" style={{ flex: '1 1 90px' }}>
            <label>Prépa (min)</label>
            <input
              className="free-comment"
              type="number"
              min={0}
              value={prep}
              onChange={(e) => setPrep(e.target.value)}
            />
          </div>
          <div className="field" style={{ flex: '1 1 90px' }}>
            <label>Cuisson (min)</label>
            <input
              className="free-comment"
              type="number"
              min={0}
              value={cook}
              onChange={(e) => setCook(e.target.value)}
            />
          </div>
        </div>

        <div>
          <div className="field-label">Ingrédients</div>
          <div className="stack" style={{ gap: 8 }}>
            {ings.map((r, idx) => (
              <div className="ing-row" key={idx}>
                <input
                  className="free-comment ing-label"
                  placeholder="Ex. 2 gousses d'ail émincées"
                  value={r.label}
                  onChange={(e) => patchIng(idx, { label: e.target.value })}
                />
                <input
                  className="free-comment ing-qty"
                  placeholder="qté"
                  inputMode="decimal"
                  value={r.qty}
                  onChange={(e) => patchIng(idx, { qty: e.target.value })}
                />
                <select
                  className="prof-select ing-unit"
                  value={r.unit}
                  onChange={(e) => patchIng(idx, { unit: e.target.value })}
                >
                  {UNITS.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
                <label
                  className="faint"
                  style={{ fontSize: 11.5, display: 'flex', alignItems: 'center', gap: 3 }}
                  title="Ingrédient optionnel"
                >
                  <input
                    type="checkbox"
                    checked={r.optional}
                    onChange={(e) => patchIng(idx, { optional: e.target.checked })}
                  />
                  opt.
                </label>
                <button
                  className="btn ghost"
                  style={{ padding: '4px 8px' }}
                  aria-label="Retirer l'ingrédient"
                  title="Retirer l'ingrédient"
                  onClick={() => setIngs((cur) => cur.filter((_, i) => i !== idx))}
                >
                  ✕
                </button>
              </div>
            ))}
          </div>
          <button
            className="btn ghost"
            style={{ marginTop: 8 }}
            onClick={() =>
              setIngs((cur) => [
                ...cur,
                // Nouvelle ligne : reprend le groupe de la précédente pour rester dedans.
                { label: '', qty: '', unit: 'none', optional: false, canonical: null,
                  group: cur[cur.length - 1]?.group ?? null },
              ])
            }
          >
            + Ajouter un ingrédient
          </button>
        </div>

        <div>
          <div className="field-label">Préparation</div>
          <div className="stack" style={{ gap: 8 }}>
            {steps.map((r, idx) => (
              <div className="row" style={{ gap: 6, alignItems: 'flex-start' }} key={idx}>
                <span
                  className="faint tnum"
                  style={{ fontSize: 12.5, fontWeight: 650, paddingTop: 9, width: 18 }}
                >
                  {idx + 1}.
                </span>
                <textarea
                  className="free-comment"
                  style={{ flex: 1, minHeight: 44, resize: 'vertical', lineHeight: 1.5 }}
                  placeholder="Décris l'étape…"
                  value={r.instruction}
                  onChange={(e) => patchStep(idx, { instruction: e.target.value })}
                />
                <button
                  className="btn ghost"
                  style={{ padding: '4px 8px' }}
                  aria-label="Retirer l'étape"
                  title="Retirer l'étape"
                  onClick={() => setSteps((cur) => cur.filter((_, i) => i !== idx))}
                >
                  ✕
                </button>
              </div>
            ))}
          </div>
          <button
            className="btn ghost"
            style={{ marginTop: 8 }}
            onClick={() =>
              setSteps((cur) => [
                ...cur,
                { instruction: '', duration: null, technique: null, safety: null },
              ])
            }
          >
            + Ajouter une étape
          </button>
        </div>

        <div className="row wrap" style={{ gap: 10 }}>
          <div className="field" style={{ flex: '1 1 200px' }}>
            <label>
              Tags <span className="opt">(séparés par des virgules)</span>
            </label>
            <input
              className="free-comment"
              placeholder="Ex. végé, rapide"
              value={tagsText}
              onChange={(e) => setTagsText(e.target.value)}
            />
          </div>
          <div className="field" style={{ flex: '1 1 200px' }}>
            <label>
              Appareils <span className="opt">(séparés par des virgules)</span>
            </label>
            <input
              className="free-comment"
              placeholder="Ex. Monsieur Cuisine"
              value={equipText}
              onChange={(e) => setEquipText(e.target.value)}
            />
          </div>
        </div>

        {errorMsg && (
          <div className="callout error">
            <span className="i">⚠️</span>
            <div>
              <b>L'enregistrement a échoué.</b> {errorMsg}
            </div>
          </div>
        )}

        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onClose}>
            Annuler
          </button>
          <button className="btn primary" disabled={saving || !title.trim()} onClick={save}>
            {saving ? '⏳ Enregistrement…' : '💾 Enregistrer'}
          </button>
        </div>
      </div>
    </Modal>
  );
}
