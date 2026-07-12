import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import * as api from '../api';
import { AddRecipeModal } from '../components/AddRecipeModal';
import { Nutri } from '../components/Nutri';
import { useDebouncedValue } from '../hooks';
import type { DishType, HouseholdEquipment, Member, RecipeCard, RecipeListResponse } from '../types';
import {
  DISH_TYPES,
  DISH_TYPE_ORDER,
  SUITABILITY,
  asGrade,
  photoFor,
  plural,
} from '../ui';

const PAGE_SIZE = 9;

interface Props {
  active: boolean;
  members: Member[];
  equipment: HouseholdEquipment[];
  onOpenRecipe: (id: number) => void;
}

function RecipeCardView({
  recipe,
  members,
  onOpen,
}: {
  recipe: RecipeCard;
  members: Member[];
  onOpen: () => void;
}) {
  const thumb = photoFor(recipe.title, recipe.dish_type);
  const tp = DISH_TYPES[recipe.dish_type];
  const grade = asGrade(recipe.equilibre);
  const totalMin = (recipe.prep_time_min ?? 0) + (recipe.cook_time_min ?? 0);
  const meta = [
    totalMin > 0 ? `${totalMin} min` : null,
    recipe.base_servings != null ? `${recipe.base_servings} pers` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  const badges = recipe.badges
    .map((b) => {
      const idx = members.findIndex((m) => m.id === b.member_id);
      if (idx === -1) return null;
      return { key: `${b.member_id}-${b.scope}`, name: members[idx].name, suit: SUITABILITY[b.suitability] };
    })
    .filter((b): b is NonNullable<typeof b> => b != null);

  return (
    <div
      className="card rcard"
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onOpen();
        }
      }}
    >
      <div className="rphoto" style={{ background: thumb.bg }}>
        {recipe.photo_url ? <img src={recipe.photo_url} alt="" /> : thumb.e}
        <span className="rtype">
          {tp.icon} {tp.single}
        </span>
      </div>
      <div className="rbody">
        <h3>{recipe.title}</h3>
        {(recipe.needs_review || badges.length > 0) && (
          <div className="adeq-row">
            {recipe.needs_review && (
              <span className="chip warn" style={{ fontSize: 11, padding: '2px 8px' }}>
                🆕 À relire
              </span>
            )}
            {badges.map((b) => (
              <span
                key={b.key}
                className={`chip ${b.suit.chip}`}
                style={{ fontSize: 11, padding: '2px 8px' }}
              >
                {b.name} · {b.suit.label}
              </span>
            ))}
          </div>
        )}
        <div className="row between" style={{ marginTop: 'auto' }}>
          {grade ? <Nutri grade={grade} small title="Équilibre global" /> : <span />}
          <span className="rmeta" style={{ margin: 0 }}>
            {meta || '—'}
          </span>
        </div>
      </div>
    </div>
  );
}

export function LibraryScreen({ active, members, equipment, onOpenRecipe }: Props) {
  const [dishType, setDishType] = useState<DishType | 'all'>('all');
  const [query, setQuery] = useState('');
  const [equipmentId, setEquipmentId] = useState<number | 'all'>('all');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<RecipeListResponse | null>(null);
  const [error, setError] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  // Incrémenté quand une fiche vient d'être créée : force le rechargement de la liste.
  const [reloadTick, setReloadTick] = useState(0);

  const debouncedQuery = useDebouncedValue(query.trim(), 250);

  useEffect(() => {
    let cancelled = false;
    api
      .listRecipes({
        dish_type: dishType === 'all' ? undefined : dishType,
        equipment_id: equipmentId === 'all' ? undefined : equipmentId,
        q: debouncedQuery || undefined,
        page,
        page_size: PAGE_SIZE,
      })
      .then((res) => {
        if (cancelled) return;
        setError(false);
        setData(res);
        // La page demandée peut dépasser après un filtrage : on recale.
        if (res.pages > 0 && page > res.pages) setPage(res.pages);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [dishType, equipmentId, debouncedQuery, page, reloadTick]);

  const activeEquipment = useMemo(() => equipment.filter((e) => e.active), [equipment]);

  // Si l'appareil filtré est désactivé/supprimé côté Profils, on relâche le filtre.
  useEffect(() => {
    if (equipmentId !== 'all' && !activeEquipment.some((e) => e.equipment_id === equipmentId)) {
      setEquipmentId('all');
      setPage(1);
    }
  }, [activeEquipment, equipmentId]);

  const filtering = dishType !== 'all' || debouncedQuery !== '' || equipmentId !== 'all';

  const resetFilters = () => {
    setDishType('all');
    setQuery('');
    setEquipmentId('all');
    setPage(1);
  };

  const typeChips = (['all', ...DISH_TYPE_ORDER] as const).map((t) => {
    const count =
      t === 'all' ? (data?.total_all ?? 0) : (data?.counts_by_type[t as DishType] ?? 0);
    const label = t === 'all' ? 'Tous' : `${DISH_TYPES[t as DishType].icon} ${DISH_TYPES[t as DishType].label}`;
    return (
      <button
        key={t}
        className="type-chip"
        aria-pressed={dishType === t}
        onClick={() => {
          setDishType(t as DishType | 'all');
          setPage(1);
        }}
      >
        {label} <span className="ct">{count}</span>
      </button>
    );
  });

  const pages = data?.pages ?? 1;
  const pageButtons: ReactNode[] = [];
  if (pages > 1) {
    pageButtons.push(
      <button
        key="prev"
        className="page-btn"
        disabled={page === 1}
        aria-label="Précédent"
        onClick={() => setPage((p) => Math.max(1, p - 1))}
      >
        ←
      </button>,
    );
    for (let p = 1; p <= pages; p++) {
      pageButtons.push(
        <button
          key={p}
          className="page-btn"
          aria-current={p === page}
          onClick={() => setPage(p)}
        >
          {p}
        </button>,
      );
    }
    pageButtons.push(
      <button
        key="next"
        className="page-btn"
        disabled={page === pages}
        aria-label="Suivant"
        onClick={() => setPage((p) => Math.min(pages, p + 1))}
      >
        →
      </button>,
    );
  }

  return (
    <section className={active ? 'screen active' : 'screen'} id="bibliotheque">
      <div className="screen-head">
        <div>
          <div className="eyebrow">Bibliothèque</div>
          <h1>Toutes nos recettes</h1>
          <p className="sub">
            Tous types confondus — plats, entrées, desserts, gâteaux. Numérisées depuis le papier,
            notées sur des critères santé, et étiquetées « pour qui ça marche ».
          </p>
        </div>
        <button className="btn primary" onClick={() => setAddOpen(true)}>
          <span aria-hidden="true" style={{ fontWeight: 700, fontSize: 17, lineHeight: 1 }}>
            +
          </span>{' '}
          Ajouter une recette
        </button>
      </div>

      <div className="lib-types">{typeChips}</div>

      <div className="lib-controls">
        <div className="searchbar">
          <span className="si">🔍</span>
          <input
            type="search"
            placeholder="Rechercher une recette, un ingrédient…"
            aria-label="Rechercher une recette"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <select
          className="device-select"
          aria-label="Filtrer par appareil"
          value={equipmentId === 'all' ? 'all' : String(equipmentId)}
          onChange={(e) => {
            setEquipmentId(e.target.value === 'all' ? 'all' : Number(e.target.value));
            setPage(1);
          }}
        >
          <option value="all">🔧 Tous les appareils</option>
          {activeEquipment.map((e) => (
            <option key={e.id} value={String(e.equipment_id)}>
              {e.name}
            </option>
          ))}
        </select>
        <span className="lib-count">
          {data ? plural(data.total, 'recette') + (filtering ? ' · filtré' : '') : ''}
        </span>
      </div>

      <div className="grid g-3">
        {error && (
          <div className="lib-empty">Impossible de charger les recettes pour le moment.</div>
        )}
        {!error && data && data.items.length === 0 && (
          <div className="lib-empty">
            Aucune recette ne correspond.{' '}
            <a
              className="link"
              href="#"
              onClick={(e) => {
                e.preventDefault();
                resetFilters();
              }}
            >
              Réinitialiser les filtres
            </a>
          </div>
        )}
        {!error &&
          data?.items.map((r) => (
            <RecipeCardView
              key={r.id}
              recipe={r}
              members={members}
              onOpen={() => onOpenRecipe(r.id)}
            />
          ))}
      </div>

      <div className="pagination">{pageButtons}</div>

      {addOpen && (
        <AddRecipeModal
          onClose={() => setAddOpen(false)}
          onCreated={() => setReloadTick((t) => t + 1)}
          onOpenRecipe={(id) => {
            setAddOpen(false);
            onOpenRecipe(id);
          }}
        />
      )}
    </section>
  );
}
