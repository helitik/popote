import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { registerSW } from 'virtual:pwa-register';

import App from './App';
import './styles.css';

// Service worker : mise à jour silencieuse. On préchauffe le cache avec la
// bibliothèque COMPLÈTE (listes paginées + chaque fiche) pour la consultation
// hors-ligne sur la tablette — best-effort, séquentiel, au plus une fois par
// jour (le stale-while-revalidate entretient ensuite le cache au fil de l'eau).
// Les fetch ne sont interceptés (donc mis en cache) qu'une fois la page
// CONTRÔLÉE par le SW — à la toute première visite, on attend controllerchange.
const WARM_KEY = 'popote-warm-at';

async function warmOfflineCache(): Promise<void> {
  try {
    const last = Number(localStorage.getItem(WARM_KEY) ?? 0);
    if (Date.now() - last < 24 * 60 * 60 * 1000) return;
    const first = await fetch('/api/recipes?page_size=60'); // 60 = plafond de l'API
    if (!first.ok) return;
    const data = (await first.json()) as { items: { id: number }[]; pages: number };
    let items = data.items;
    for (let page = 2; page <= Math.min(data.pages, 5); page++) {
      const res = await fetch(`/api/recipes?page_size=60&page=${page}`);
      if (res.ok) items = items.concat(((await res.json()) as { items: { id: number }[] }).items);
    }
    for (const item of items) {
      await fetch(`/api/recipes/${item.id}`);
    }
    localStorage.setItem(WARM_KEY, String(Date.now()));
  } catch {
    /* hors-ligne ou API indisponible : on retentera à la prochaine visite */
  }
}

registerSW({
  onRegisteredSW() {
    if (navigator.serviceWorker.controller) void warmOfflineCache();
    else
      navigator.serviceWorker.addEventListener(
        'controllerchange',
        () => void warmOfflineCache(),
        { once: true },
      );
  },
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
