import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { registerSW } from 'virtual:pwa-register';

import App from './App';
import './styles.css';

// Service worker : mise à jour silencieuse. Au premier enregistrement,
// on préchauffe le cache avec la bibliothèque complète pour la consultation
// hors-ligne (les fiches se cachent ensuite à la visite). Le fetch n'est
// intercepté (donc mis en cache) qu'une fois la page CONTRÔLÉE par le SW —
// à la toute première visite, on attend controllerchange (clientsClaim).
registerSW({
  onRegisteredSW() {
    const warm = () =>
      fetch('/api/recipes?page_size=60').catch(() => {
        /* préchauffage best-effort, silencieux hors-ligne (60 = max de l'API) */
      });
    if (navigator.serviceWorker.controller) warm();
    else navigator.serviceWorker.addEventListener('controllerchange', warm, { once: true });
  },
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
