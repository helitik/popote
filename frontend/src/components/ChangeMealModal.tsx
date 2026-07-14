import { useEffect, useState } from 'react';

import * as api from '../api';
import { useDebouncedValue } from '../hooks';
import type { DishType, MealOut, PlanRecipe } from '../types';
import { photoFor } from '../ui';
import { Modal } from './Modal';

interface Props {
  meal: MealOut;
  /** Jour français en minuscules (« mardi ») pour le titre. */
  dayLabel: string;
  onClose: () => void;
  /** Le plat est changé côté serveur (tup J+1 recalé) — le parent refetch le plan. */
  onChanged: () => void;
}

/** Forme commune aux suggestions du planning et aux cartes de la bibliothèque. */
interface AltItem {
  id: number;
  title: string;
  dish_type: DishType;
  batch_friendly: boolean;
  total_time_min: number | null;
  photo_url: string | null;
  tags: string[];
}

function AltRow({ item, busy, onChoose }: { item: AltItem; busy: boolean; onChoose: () => void }) {
  const thumb = photoFor(item.title, item.dish_type);
  const metaChips = [
    item.total_time_min != null && item.total_time_min > 0 ? `⏱ ${item.total_time_min} min` : null,
    item.batch_friendly ? '🍱 batch ×2' : null,
    ...item.tags.slice(0, 3),
  ].filter((c): c is string => c != null);
  return (
    <div className="alt">
      <div className="em" style={{ background: thumb.bg }}>
        {item.photo_url ? <img src={item.photo_url} alt="" /> : thumb.e}
      </div>
      <div style={{ minWidth: 0 }}>
        <div className="t">{item.title}</div>
        {metaChips.length > 0 && (
          <div className="meta">
            {metaChips.map((c) => (
              <span key={c} className="chip neutral" style={{ fontSize: 11, padding: '2px 8px' }}>
                {c}
              </span>
            ))}
          </div>
        )}
      </div>
      <button className="btn primary" onClick={onChoose} disabled={busy}>
        Choisir
      </button>
    </div>
  );
}

/** Popin « ✏️ Modifier » d'un repas planifié : 4 présélections du serveur +
    « Voir plus » qui déplie la bibliothèque des plats (recherche débouncée). */
export function ChangeMealModal({ meal, dayLabel, onClose, onChanged }: Props) {
  const isMidi = meal.meal_type === 'leftover_lunch';

  const [suggestions, setSuggestions] = useState<PlanRecipe[] | null>(null);
  const [suggestionsError, setSuggestionsError] = useState(false);
  const [browseOpen, setBrowseOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [library, setLibrary] = useState<AltItem[] | null>(null);
  const [libraryError, setLibraryError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const debouncedQuery = useDebouncedValue(query.trim(), 250);

  useEffect(() => {
    let cancelled = false;
    api
      .getMealSuggestions(meal.id)
      .then((items) => {
        if (!cancelled) setSuggestions(items);
      })
      .catch(() => {
        if (!cancelled) {
          setSuggestions([]);
          setSuggestionsError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [meal.id]);

  // Bibliothèque (dépliée à la demande) — un dîner ne peut être qu'un plat ;
  // un tup dédié accepte aussi les entrées (salades…), comme côté serveur.
  useEffect(() => {
    if (!browseOpen) return;
    let cancelled = false;
    setLibraryError(false);
    const types: DishType[] = isMidi ? ['main', 'starter'] : ['main'];
    Promise.all(
      types.map((t) =>
        api.listRecipes({ dish_type: t, q: debouncedQuery || undefined, page: 1, page_size: 50 }),
      ),
    )
      .then((responses) => {
        if (cancelled) return;
        setLibrary(
          responses
            .flatMap((res) => res.items)
            .sort((a, b) => a.title.localeCompare(b.title, 'fr'))
            .map((r) => ({
              id: r.id,
              title: r.title,
              dish_type: r.dish_type,
              batch_friendly: r.batch_friendly,
              total_time_min: (r.prep_time_min ?? 0) + (r.cook_time_min ?? 0) || null,
              photo_url: r.photo_url,
              tags: r.tags,
            })),
        );
      })
      .catch(() => {
        if (!cancelled) {
          setLibrary([]);
          setLibraryError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [browseOpen, debouncedQuery, isMidi]);

  const choose = (recipeId: number) => {
    setBusy(true);
    setErrorMsg('');
    api
      .changeMeal(meal.id, recipeId)
      .then(() => {
        onChanged();
        onClose();
      })
      .catch((err: unknown) => {
        setErrorMsg(err instanceof Error ? err.message : 'Le changement de plat a échoué.');
        setBusy(false);
      });
  };

  return (
    <Modal title={`Modifier le ${isMidi ? 'midi' : 'dîner'} de ${dayLabel}`} onClose={onClose}>
      <p className="hint">
        Popote propose des plats qui respectent les mêmes contraintes (profils, équilibre de la
        semaine, stocks).{' '}
        {isMidi
          ? 'Choisis le tup du midi — froid ou vite réchauffé, c’est parfait.'
          : 'Choisis-en un — le déjeuner du lendemain se recale (si le nouveau plat ne laisse pas de restes, une ligne « Tup à choisir » apparaît demain midi).'}
      </p>

      {/* Présélections masquées dès qu'on déplie la bibliothèque : on ne garde
          qu'une seule liste de plats à l'écran à la fois. */}
      {!browseOpen && suggestions == null && (
        <div className="gen-state">
          <div className="spinner" />
          <div className="faint">Popote présélectionne des plats…</div>
        </div>
      )}
      {!browseOpen && suggestions != null && suggestions.length === 0 && (
        <p className="faint" style={{ fontSize: 13 }}>
          {suggestionsError
            ? 'Impossible de charger les présélections — la bibliothèque reste disponible ci-dessous.'
            : 'Pas de présélection disponible — pioche directement dans la bibliothèque.'}
        </p>
      )}
      {!browseOpen && suggestions != null && suggestions.length > 0 && (
        <div className="grid" style={{ gap: 11 }}>
          {suggestions.map((r) => (
            <AltRow key={r.id} item={r} busy={busy} onChoose={() => choose(r.id)} />
          ))}
        </div>
      )}

      <button
        className="btn"
        style={{ width: '100%', justifyContent: 'center', marginTop: 2 }}
        onClick={() => setBrowseOpen((v) => !v)}
      >
        {browseOpen ? '▲ Masquer la bibliothèque' : '🔍 Voir plus de plats de la bibliothèque'}
      </button>

      {browseOpen && (
        <>
          <hr className="divider" style={{ margin: '4px 0 2px' }} />
          <div className="searchbar" style={{ maxWidth: 'none' }}>
            <span className="si">🔍</span>
            <input
              type="search"
              placeholder="Rechercher un plat…"
              aria-label="Rechercher un plat"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              autoFocus
            />
          </div>
          <p className="hint" style={{ margin: '0 0 2px' }}>
            {isMidi ? (
              <>
                Un tup peut être un <b>plat</b> ou une <b>entrée</b> (salade…) — jamais un dessert.
              </>
            ) : (
              <>
                Seuls les <b>plats</b> alimentent le planning (pas les entrées, desserts ni
                gâteaux).
              </>
            )}
          </p>
          <div className="grid" style={{ gap: 9, maxHeight: 340, overflow: 'auto' }}>
            {library == null && (
              <div className="gen-state">
                <div className="spinner" />
                <div className="faint">Chargement des plats…</div>
              </div>
            )}
            {library != null && library.length === 0 && (
              <p className="faint" style={{ padding: '8px 2px', fontSize: 13 }}>
                {libraryError ? 'Impossible de charger les plats.' : 'Aucun plat ne correspond.'}
              </p>
            )}
            {library?.map((r) => (
              <AltRow key={r.id} item={r} busy={busy} onChoose={() => choose(r.id)} />
            ))}
          </div>
        </>
      )}

      {errorMsg && (
        <div className="callout error">
          <span className="i">⚠️</span>
          <div>{errorMsg}</div>
        </div>
      )}
    </Modal>
  );
}
