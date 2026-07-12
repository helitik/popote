import { useCallback, useEffect, useState } from 'react';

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

/** Sous-vue du flux recette : fiche (null) → adapter → cuisine. Rien n'est
    persisté : « qui mange » et portions sont éphémères. */
type RecipeSubView =
  | { kind: 'adapter'; title: string; init?: { memberIds: number[]; servings: number } }
  | { kind: 'cuisine'; resolution: AdaptResolution };

const THEME_KEY = 'popote-theme';

function currentTheme(): Theme {
  const t = document.documentElement.getAttribute('data-theme');
  if (t === 'light' || t === 'dark') return t;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export default function App() {
  const [tab, setTab] = useState<Tab>('semaine');
  const [recipeId, setRecipeId] = useState<number | null>(null);
  const [subView, setSubView] = useState<RecipeSubView | null>(null);
  const [theme, setThemeState] = useState<Theme>(currentTheme);
  const [netDown, setNetDown] = useState(false);

  // Données partagées entre écrans (membres, appareils, foyer).
  const [members, setMembers] = useState<Member[]>([]);
  const [equipment, setEquipment] = useState<HouseholdEquipment[]>([]);
  const [household, setHousehold] = useState<Household | null>(null);

  useEffect(() => {
    api.onNetworkChange(setNetDown);
    api.listMembers().then(setMembers).catch(() => {});
    api.listEquipment().then(setEquipment).catch(() => {});
    api.getHousehold().then(setHousehold).catch(() => {});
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

  const screen = recipeId != null ? (subView?.kind ?? 'recette') : tab;

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [screen, recipeId]);

  const goTab = (t: Tab) => {
    setRecipeId(null);
    setSubView(null);
    setTab(t);
  };

  const openRecipe = useCallback((id: number) => {
    setSubView(null);
    setRecipeId(id);
  }, []);
  const closeRecipe = useCallback(() => {
    setSubView(null);
    setRecipeId(null);
  }, []);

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
        <WeekScreen active={screen === 'semaine'} />
        <LibraryScreen
          active={screen === 'bibliotheque'}
          members={members}
          equipment={equipment}
          onOpenRecipe={openRecipe}
        />
        <IdeasScreen active={screen === 'idees'} />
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
        {recipeId != null && subView == null && (
          <RecipeScreen
            recipeId={recipeId}
            members={members}
            onBack={closeRecipe}
            onAdapt={(title) => setSubView({ kind: 'adapter', title })}
          />
        )}
        {recipeId != null && subView?.kind === 'adapter' && (
          <AdapterScreen
            recipeId={recipeId}
            title={subView.title}
            members={members}
            initial={subView.init}
            onBack={() => setSubView(null)}
            onCook={(resolution) => setSubView({ kind: 'cuisine', resolution })}
          />
        )}
        {recipeId != null && subView?.kind === 'cuisine' && (
          <CookScreen
            resolution={subView.resolution}
            onBack={() =>
              setSubView({
                kind: 'adapter',
                title: subView.resolution.title,
                init: {
                  memberIds: subView.resolution.member_verdicts.map((v) => v.member_id),
                  servings: subView.resolution.servings,
                },
              })
            }
            onExit={() => setSubView(null)}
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
