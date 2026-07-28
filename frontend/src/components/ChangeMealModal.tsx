import { useEffect, useState } from 'react';

import * as api from '../api';
import { useDebouncedValue } from '../hooks';
import type { DishType, MealOut, WeekPlanOut } from '../types';
import { photoFor } from '../ui';
import { Modal } from './Modal';
import { SwapDaysList } from './SwapDaysList';

interface Props {
  meal: MealOut;
  /** Jour français en minuscules (« mardi ») pour le titre. */
  dayLabel: string;
  /** La semaine affichée — l'échange de jours a besoin des autres dîners. */
  plan: WeekPlanOut;
  todayIso: string;
  onClose: () => void;
  /** Le plat est changé côté serveur (tup J+1 recalé) — le parent refetch le plan. */
  onChanged: () => void;
  /** Échange de jours : le serveur renvoie la semaine entière, déjà à jour. */
  onSwapped: (plan: WeekPlanOut) => void;
}

/** Carte réduite d'un plat de la bibliothèque. */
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

/** Popin « ✏️ Modifier » d'un repas planifié. Deux gestes, une seule liste à
    l'écran à la fois : échanger le menu avec un autre jour de la semaine, ou
    déplier la bibliothèque des plats (recherche débouncée).
    Un jour passé ne change plus de plat (409 serveur) : seul l'échange reste. */
export function ChangeMealModal({
  meal,
  dayLabel,
  plan,
  todayIso,
  onClose,
  onChanged,
  onSwapped,
}: Props) {
  const isMidi = meal.meal_type === 'leftover_lunch';
  const isPast = meal.date < todayIso;
  // Le serveur ne permute que des dîners, et il en faut deux.
  const swappable =
    !isMidi && plan.meals.filter((m) => m.meal_type === 'dinner').length > 1;
  const canPickDish = !isPast;

  // Sans échange à proposer (un midi), la bibliothèque est le seul geste : on
  // l'ouvre d'emblée plutôt que de faire cliquer sur un bouton unique.
  const [browseOpen, setBrowseOpen] = useState(canPickDish && !swappable);
  const [query, setQuery] = useState('');
  const [library, setLibrary] = useState<AltItem[] | null>(null);
  const [libraryError, setLibraryError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const debouncedQuery = useDebouncedValue(query.trim(), 250);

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

  // Court : sur mobile chaque ligne de texte repousse la liste hors de l'écran.
  let hint: string;
  if (isMidi) {
    hint = 'Choisis le tup du midi — froid ou vite réchauffé, c’est parfait.';
  } else if (isPast) {
    hint = 'Le plat d’un jour passé ne se change plus, mais son menu s’échange encore.';
  } else {
    hint =
      'Échange le menu avec un autre jour, ou pioche un autre plat dans la bibliothèque. Le déjeuner du lendemain se recale dans les deux cas.';
  }

  return (
    <Modal title={`Modifier le ${isMidi ? 'midi' : 'dîner'} de ${dayLabel}`} onClose={onClose} sheet>
      {/* Masqué dès que la bibliothèque est dépliée : sur mobile ce paragraphe
          lui mange la moitié de l'écran. */}
      {(!browseOpen || !swappable) && <p className="hint">{hint}</p>}

      {/* Une seule liste à l'écran à la fois : l'échange s'efface au profit
          de la bibliothèque. */}
      {!browseOpen && swappable && (
        <div className="field">
          <label>Échanger avec un autre jour</label>
          <SwapDaysList
            meal={meal}
            plan={plan}
            todayIso={todayIso}
            onSwapped={(updated) => {
              onSwapped(updated);
              onClose();
            }}
          />
        </div>
      )}

      {canPickDish && swappable && (
        <button
          className="btn"
          style={{ width: '100%', justifyContent: 'center', marginTop: 2 }}
          onClick={() => setBrowseOpen((v) => !v)}
        >
          {browseOpen ? '▲ Masquer la bibliothèque' : '🔍 Choisir un autre plat dans la bibliothèque'}
        </button>
      )}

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
          <div className="pick-list">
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
