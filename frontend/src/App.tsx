import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import * as api from './api';
import { BookIcon, BulbIcon, PeopleIcon } from './components/icons';
import { AdapterScreen } from './screens/AdapterScreen';
import { CookScreen } from './screens/CookScreen';
import { IdeasScreen } from './screens/IdeasScreen';
import { LibraryScreen } from './screens/LibraryScreen';
import { ProfilesScreen } from './screens/ProfilesScreen';
import { RecipeScreen } from './screens/RecipeScreen';
import { WeekScreen } from './screens/WeekScreen';
import type { AdaptResolution, Household, HouseholdEquipment, Member } from './types';

export type Tab = 'semaine' | 'bibliotheque' | 'idees' | 'profils';
export type Theme = 'light' | 'dark';

/** Onglet ↔ segment d'URL. Semaine est l'accueil, servi directement sur `/`.
    La fiche et le flux Adapter/cuisine vivent sous
    `/recettes/:id[/adapter|/cuisine]` ; l'onglet Recettes reste allumé. */
const TAB_PATH: Record<Tab, string> = {
  semaine: '',
  bibliotheque: 'recettes',
  idees: 'idees',
  profils: 'profils',
};

const THEME_KEY = 'popote-theme';

function currentTheme(): Theme {
  const t = document.documentElement.getAttribute('data-theme');
  if (t === 'light' || t === 'dark') return t;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

/** Charge la résolution du mode cuisine. En navigation normale elle arrive via
    l'état de navigation (instantané) ; au rechargement / lien partagé elle est
    re-dérivée depuis l'URL (`?membres=&portions=`), l'adaptation étant un GET
    pur déterminé par (recette, membres, portions). */
function CookRoute({
  recipeId,
  memberIds,
  servings,
  stateResolution,
  onServings,
  onBack,
  onExit,
}: {
  recipeId: number;
  memberIds: number[];
  servings: number;
  stateResolution: AdaptResolution | null;
  onServings: (n: number) => void;
  onBack: () => void;
  onExit: () => void;
}) {
  const [res, setRes] = useState<AdaptResolution | null>(stateResolution);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const idsKey = memberIds.join(',');
  // Une liste vide est dérivable : c'est le choix « personne / recette d'origine ».
  const derivable = Number.isFinite(servings) && servings > 0;

  useEffect(() => {
    if (stateResolution) {
      setRes(stateResolution);
      return;
    }
    if (!derivable) {
      setError(true);
      return;
    }
    let cancelled = false;
    setError(false);
    setLoading(true);
    api
      .adaptRecipe(recipeId, idsKey ? idsKey.split(',').map(Number) : [], servings)
      .then((r) => {
        if (!cancelled) {
          setRes(r);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError(true);
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [recipeId, idsKey, servings, stateResolution, derivable]);

  if (error) {
    return (
      <section className="screen active" id="cuisine">
        <div className="row" style={{ marginBottom: 14 }}>
          <button className="btn ghost" onClick={onBack}>
            ← Adapter
          </button>
        </div>
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Impossible de préparer le mode cuisine — reprends l'adaptation.</p>
        </div>
      </section>
    );
  }

  if (!res) {
    return (
      <section className="screen active" id="cuisine">
        <div className="card" style={{ padding: '42px 24px', textAlign: 'center' }}>
          <p className="muted">Préparation du mode cuisine…</p>
        </div>
      </section>
    );
  }

  return (
    <CookScreen
      resolution={res}
      loading={loading}
      onServings={onServings}
      onBack={onBack}
      onExit={onExit}
    />
  );
}

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();

  const [theme, setThemeState] = useState<Theme>(currentTheme);
  const [netDown, setNetDown] = useState(false);

  // Données partagées entre écrans (membres, appareils, foyer).
  const [members, setMembers] = useState<Member[]>([]);
  // Liste des membres reçue (même vide) : l'écran Adapter sait alors que sa
  // sélection par défaut « tout le foyer » est complète.
  const [membersReady, setMembersReady] = useState(false);
  const [equipment, setEquipment] = useState<HouseholdEquipment[]>([]);
  const [household, setHousehold] = useState<Household | null>(null);
  // Idées en attente de décision — pastille de l'onglet Propositions.
  // Chargé au montage, puis tenu à jour par IdeasScreen (décisions, fournées).
  const [ideaCount, setIdeaCount] = useState(0);

  useEffect(() => {
    api.onNetworkChange(setNetDown);
    api
      .listMembers()
      .then(setMembers)
      .catch(() => {})
      .finally(() => setMembersReady(true));
    api.listEquipment().then(setEquipment).catch(() => {});
    api.getHousehold().then(setHousehold).catch(() => {});
    api
      .listIdeas()
      .then((items) => setIdeaCount(items.length))
      .catch(() => {});
  }, []);

  const setTheme = useCallback((t: Theme) => {
    document.documentElement.setAttribute('data-theme', t);
    try {
      localStorage.setItem(THEME_KEY, t);
    } catch {
      /* stockage indisponible : le thème vaut pour la session */
    }
    setThemeState(t);
  }, []);

  // ── Navigation dérivée de l'URL ────────────────────────────────────────────
  const segments = location.pathname.split('/').filter(Boolean);
  const isRecipe = segments[0] === 'recettes' && segments[1] != null && /^\d+$/.test(segments[1]);
  const recipeId = isRecipe ? Number(segments[1]) : null;
  const sub = recipeId != null ? segments[2] : undefined; // 'adapter' | 'cuisine' | undefined

  const tab: Tab =
    segments[0] === 'recettes'
      ? 'bibliotheque'
      : segments[0] === 'idees'
        ? 'idees'
        : segments[0] === 'profils'
          ? 'profils'
          : 'semaine';

  const screen =
    recipeId != null
      ? sub === 'adapter'
        ? 'adapter'
        : sub === 'cuisine'
          ? 'cuisine'
          : 'recette'
      : tab;

  // Sélection « qui mange + portions » du sous-flux, portée par l'URL.
  // `membres` vide mais présent = choix explicite « personne » (recette d'origine) ;
  // absent = pas encore de choix, l'adaptation part sur tout le foyer.
  const params = new URLSearchParams(location.search);
  const membres = params.get('membres');
  const memberIds = (membres ?? '')
    .split(',')
    .map(Number)
    .filter((n) => Number.isFinite(n) && n > 0);
  const servings = Number(params.get('portions'));
  const subSelection =
    membres != null && Number.isFinite(servings) && servings > 0
      ? { memberIds, servings }
      : undefined;
  // Titre passé au vol par la fiche (évite un flash) — perdu au rechargement,
  // où AdapterScreen retombe sur le titre de la résolution.
  const navTitle = (location.state as { title?: string } | null)?.title ?? '';
  const navResolution = (location.state as { resolution?: AdaptResolution } | null)?.resolution ?? null;

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.pathname]);

  const goTab = (t: Tab) => {
    const path = `/${TAB_PATH[t]}`;
    // Reclic sur l'onglet déjà actif : le pathname ne change pas (l'effet
    // scrollTo ci-dessus ne se déclenche donc pas), on remonte en haut nous-mêmes.
    if (location.pathname === path) {
      const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
    } else {
      navigate(path);
    }
  };
  const openRecipe = useCallback(
    (id: number) => navigate(`/recettes/${id}`),
    [navigate],
  );

  const goCook = (resolution: AdaptResolution) => {
    const ids = resolution.member_verdicts.map((v) => v.member_id).join(',');
    navigate(
      `/recettes/${resolution.recipe_id}/cuisine?membres=${ids}&portions=${resolution.servings}`,
      { state: { resolution } },
    );
  };

  // Sur la fiche recette (écran contextuel), l'onglet Recettes reste allumé.
  const isCurrent = (t: Tab) => tab === t && (recipeId == null || t === 'bibliotheque');

  return (
    <>
      <div className="topbar">
        <div className="topbar-inner">
          <div className="logo">
            <img className="mark" alt="Popote" width={60} height={60} src="/popote-mark.png" />
            <div>
              <div className="name">
                Po<b>pote</b>
              </div>
              <div className="tag">cuisine pour votre foyer</div>
            </div>
          </div>
          <nav className="tabs" aria-label="Navigation principale">
            <button
              className="tab tab-home"
              aria-current={isCurrent('semaine')}
              onClick={() => goTab('semaine')}
            >
              <img className="ti ti-logo" alt="" aria-hidden="true" src="/popote-mark.png" />
              <span className="tl">Semaine</span>
              <span className="tm">Semaine</span>
            </button>
            <button
              className="tab"
              aria-current={isCurrent('bibliotheque')}
              onClick={() => goTab('bibliotheque')}
            >
              <BookIcon />
              <span className="tl">Bibliothèque</span>
              <span className="tm">Recettes</span>
            </button>
            <button className="tab" aria-current={isCurrent('idees')} onClick={() => goTab('idees')}>
              <BulbIcon />
              <span className="tl">Propositions</span>
              <span className="tm">Idées</span>
              {ideaCount > 0 && <span className="pill-count">{ideaCount}</span>}
            </button>
            <button
              className="tab"
              aria-current={isCurrent('profils')}
              onClick={() => goTab('profils')}
            >
              <PeopleIcon />
              <span className="tl">Profils</span>
              <span className="tm">Profils</span>
            </button>
          </nav>
          <button
            className="theme-btn"
            title="Changer de thème"
            aria-label="Changer de thème"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          >
            {theme === 'dark' ? '☀️' : '🌙'}
          </button>
        </div>
      </div>

      <div className="app">
        <WeekScreen active={screen === 'semaine'} onOpenRecipe={openRecipe} />
        <LibraryScreen
          active={screen === 'bibliotheque'}
          members={members}
          equipment={equipment}
          onOpenRecipe={openRecipe}
        />
        <IdeasScreen
          active={screen === 'idees'}
          members={members}
          onOpenRecipe={openRecipe}
          onCountChange={setIdeaCount}
        />
        <ProfilesScreen
          active={screen === 'profils'}
          household={household}
          members={members}
          onMembersChange={setMembers}
          equipment={equipment}
          onEquipmentChange={setEquipment}
          theme={theme}
          onSetTheme={setTheme}
        />
        {screen === 'recette' && recipeId != null && (
          <RecipeScreen
            recipeId={recipeId}
            members={members}
            onBack={() => navigate(`/${TAB_PATH.bibliotheque}`)}
            onAdapt={(title) => navigate(`/recettes/${recipeId}/adapter`, { state: { title } })}
          />
        )}
        {screen === 'adapter' && recipeId != null && (
          <AdapterScreen
            recipeId={recipeId}
            title={navTitle}
            members={members}
            membersReady={membersReady}
            initial={subSelection}
            onBack={() => navigate(`/recettes/${recipeId}`)}
            onCook={goCook}
          />
        )}
        {screen === 'cuisine' && recipeId != null && (
          <CookRoute
            recipeId={recipeId}
            memberIds={memberIds}
            servings={servings}
            stateResolution={navResolution}
            onServings={(n) =>
              navigate(
                `/recettes/${recipeId}/cuisine?membres=${memberIds.join(',')}&portions=${n}`,
                { replace: true },
              )
            }
            onBack={() =>
              navigate(
                `/recettes/${recipeId}/adapter?membres=${memberIds.join(',')}&portions=${servings}`,
              )
            }
            onExit={() => navigate(`/recettes/${recipeId}`)}
          />
        )}
      </div>

      {netDown && (
        <div className="net-banner" role="status">
          Impossible de joindre le serveur — les données peuvent être incomplètes.
        </div>
      )}
    </>
  );
}
