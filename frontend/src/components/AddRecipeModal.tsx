import { useEffect, useRef, useState } from 'react';

import * as api from '../api';
import type { BriefCreateResult } from '../types';
import { DISH_TYPES, photoFor } from '../ui';
import { Modal } from './Modal';

const MAX_PHOTOS = 4;

const BRIEF_HINTS = [
  '🌡 Utilise le potager',
  '🐟 Riche en oméga-3',
  '⏱ Rapide (< 30 min)',
  '🤰 Compatible grossesse',
];

interface PickedPhoto {
  file: File;
  url: string; // object URL d'aperçu, révoqué au retrait / à la fermeture
}

type Phase = 'form' | 'loading' | 'done' | 'error';

interface Props {
  onClose: () => void;
  /** La fiche est créée côté serveur : la bibliothèque doit se recharger. */
  onCreated: () => void;
  onOpenRecipe: (id: number) => void;
}

export function AddRecipeModal({ onClose, onCreated, onOpenRecipe }: Props) {
  const [name, setName] = useState('');
  const [brief, setBrief] = useState('');
  const [photos, setPhotos] = useState<PickedPhoto[]>([]);
  const [phase, setPhase] = useState<Phase>('form');
  const [result, setResult] = useState<BriefCreateResult | null>(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [hadPhotos, setHadPhotos] = useState(false);
  const briefRef = useRef<HTMLTextAreaElement>(null);
  const photosRef = useRef(photos);
  photosRef.current = photos;

  // Les object URLs sont libérées si la popin se ferme en cours de route.
  useEffect(
    () => () => {
      for (const p of photosRef.current) URL.revokeObjectURL(p.url);
    },
    [],
  );

  const canGenerate = brief.trim() !== '' || photos.length > 0;

  const addPhotos = (files: FileList | null) => {
    if (!files) return;
    setPhotos((cur) => {
      const room = MAX_PHOTOS - cur.length;
      const picked = Array.from(files)
        .slice(0, Math.max(0, room))
        .map((file) => ({ file, url: URL.createObjectURL(file) }));
      return [...cur, ...picked];
    });
  };

  const removePhoto = (url: string) => {
    URL.revokeObjectURL(url);
    setPhotos((cur) => cur.filter((p) => p.url !== url));
  };

  const appendHint = (txt: string) => {
    setBrief((cur) => (cur.trim() ? `${cur.trim()}\n· ${txt}` : `· ${txt}`));
    briefRef.current?.focus();
  };

  const generate = () => {
    if (!canGenerate) return;
    setHadPhotos(photos.length > 0);
    setPhase('loading');
    // Pas de timeout : la rédaction LLM peut durer 1 à 3 minutes.
    api
      .createRecipeByBrief(
        name.trim(),
        brief.trim(),
        photos.map((p) => p.file),
      )
      .then((res) => {
        onCreated();
        setResult(res);
        setPhase('done');
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : 'La rédaction de la fiche a échoué.');
        setPhase('error');
      });
  };

  return (
    <Modal title="Ajouter une recette" onClose={onClose} maxWidth={560}>
      {phase === 'form' && (
        <>
          <p className="hint">
            Donne un <b>brief</b> libre (idée, ingrédients clés, envie, contraintes) — et, si tu
            veux, un <b>nom</b> et une <b>photo d'appui</b> (page d'un livre de cuisine…). Popote
            rédige la <b>fiche structurée</b> — ingrédients normalisés, étapes, notation santé,
            jugement par profil — que tu relis ensuite.
          </p>
          <div className="field">
            <label htmlFor="addName">
              Nom de la recette <span className="opt">— optionnel, sinon Popote la titre</span>
            </label>
            <input
              id="addName"
              className="free-comment"
              placeholder="Ex. Dahl de lentilles corail au lait de coco"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="addBrief">Brief</label>
            <textarea
              id="addBrief"
              ref={briefRef}
              className="free-comment addbrief"
              placeholder="Décris l'idée en quelques lignes : ingrédients clés, inspiration, pour qui, contraintes (rapide, pauvre en sucre, potager…). Popote complète le reste."
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              autoFocus
            />
          </div>
          <div className="field">
            <label>
              Photo d'appui <span className="opt">— option, ex. page d'un livre de cuisine</span>
            </label>
            {photos.map((p) => (
              <div className="img-preview" key={p.url}>
                <img src={p.url} alt="" />
                <div className="pv-tx">
                  <div className="pv-name">{p.file.name}</div>
                  <div className="pv-note">🔍 Sera analysée · non conservée</div>
                </div>
                <button
                  type="button"
                  className="pv-x"
                  aria-label="Retirer la photo"
                  onClick={() => removePhoto(p.url)}
                >
                  ✕
                </button>
              </div>
            ))}
            {photos.length < MAX_PHOTOS && (
              <label className="img-drop">
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  hidden
                  onChange={(e) => {
                    addPhotos(e.target.files);
                    e.target.value = '';
                  }}
                />
                <span className="uz-ic">📷</span>
                <span className="uz-tx">
                  <b>Ajouter une photo à analyser</b>
                  <small>
                    Popote lit la recette dessus (vision / OCR) pour compléter la fiche. La photo
                    n'est pas conservée pour illustration.
                  </small>
                </span>
              </label>
            )}
          </div>
          <div className="reasons">
            {BRIEF_HINTS.map((h) => (
              <button type="button" className="reason-chip" key={h} onClick={() => appendHint(h)}>
                {h}
              </button>
            ))}
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
            <button className="btn" onClick={onClose}>
              Annuler
            </button>
            <button className="btn primary" disabled={!canGenerate} onClick={generate}>
              ✨ Générer la fiche
            </button>
          </div>
        </>
      )}

      {phase === 'loading' && (
        <div className="gen-state">
          <div className="spinner" />
          <div>
            <div style={{ fontWeight: 650 }}>✨ Popote rédige la fiche…</div>
            <div className="faint" style={{ fontSize: 12.5, marginTop: 3 }}>
              {hadPhotos ? 'Lecture de la photo (vision / OCR) · ' : ''}
              Normalisation des ingrédients · notation santé · jugement sécurité grossesse par
              profil
            </div>
          </div>
        </div>
      )}

      {phase === 'done' && result && (
        <>
          <div className="callout info" style={{ marginBottom: 2 }}>
            <span className="i">✓</span>
            <div>
              <b>Fiche créée.</b> Ajoutée à la bibliothèque en statut « à relire » (proposée).
            </div>
          </div>
          <div className="gen-card">
            <div className="em" style={{ background: photoFor(result.title, result.dish_type).bg }}>
              {photoFor(result.title, result.dish_type).e}
            </div>
            <div>
              <div style={{ fontWeight: 650, fontSize: 15 }}>{result.title}</div>
              <div style={{ marginTop: 6, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <span className="chip brand" style={{ fontSize: 11, padding: '2px 8px' }}>
                  {DISH_TYPES[result.dish_type].icon} {DISH_TYPES[result.dish_type].single}
                </span>
                <span className="chip neutral" style={{ fontSize: 11, padding: '2px 8px' }}>
                  {result.ingredient_count} ingrédients
                </span>
                <span className="chip neutral" style={{ fontSize: 11, padding: '2px 8px' }}>
                  notation santé lancée
                </span>
                {result.photo_analyzed && (
                  <span className="chip ok" style={{ fontSize: 11, padding: '2px 8px' }}>
                    📷 photo analysée
                  </span>
                )}
                {result.uncertain_fields.length > 0 && (
                  <span className="chip warn" style={{ fontSize: 11, padding: '2px 8px' }}>
                    champs à vérifier : {result.uncertain_fields.join(', ')}
                  </span>
                )}
              </div>
            </div>
          </div>
          <p className="faint" style={{ fontSize: 12, margin: '2px 0 0' }}>
            Relis les ingrédients et les étapes générés, puis approuve la recette. Rien n'est figé
            : tout reste éditable.
            {result.photo_analyzed && (
              <>
                {' '}
                <b>La photo d'appui a servi à l'analyse et n'est pas conservée.</b>
              </>
            )}
          </p>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end', marginTop: 6 }}>
            <button className="btn" onClick={onClose}>
              Fermer
            </button>
            <button className="btn primary" onClick={() => onOpenRecipe(result.id)}>
              Voir la fiche →
            </button>
          </div>
        </>
      )}

      {phase === 'error' && (
        <>
          <div className="callout error">
            <span className="i">⚠️</span>
            <div>
              <b>La rédaction de la fiche a échoué.</b> {errorMsg}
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
