import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { VitePWA } from 'vite-plugin-pwa';

// Cible du backend en dev (surchargée via BACKEND_URL, ex. pour les tests).
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      // Mise à jour silencieuse du service worker (pas de popin en V1).
      registerType: 'autoUpdate',
      // Le manifest statique public/manifest.webmanifest reste la source de vérité.
      manifest: false,
      // La PWA se teste sur le build, jamais sur le dev server.
      devOptions: { enabled: false },
      workbox: {
        // SPA : toute navigation retombe sur l'app shell, sauf l'API et les médias.
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/api\//, /^\/media\//],
        globPatterns: ['**/*.{js,css,html,ico,png,svg,webmanifest}'],
        runtimeCaching: [
          {
            // Recette INDIVIDUELLE et sa résolution d'adaptation (« qui mange »)
            // : état mutable, calculé sur les adaptations COURANTES. Jamais servi
            // périmé — sinon, juste après une (re)génération, l'écran Cuisiner
            // affiche « adaptations pas encore générées » alors qu'elles existent
            // (un refresh « corrigeait » en attendant la revalidation de fond).
            // Réseau d'abord, repli cache → la fiche vue reste ouvrable hors-ligne.
            // Placé AVANT la règle liste : dans Workbox, la 1re route qui matche gagne.
            urlPattern: ({ url, sameOrigin }) =>
              sameOrigin && /^\/api\/recipes\/\d+/.test(url.pathname),
            method: 'GET',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'api-recipe',
              networkTimeoutSeconds: 5,
              expiration: { maxEntries: 200, maxAgeSeconds: 30 * 24 * 60 * 60 },
              cacheableResponse: { statuses: [200] },
            },
          },
          {
            // Liste / recherche de recettes : réseau d'abord, repli cache. Le
            // champ `photo_url` (vignette) change après un ajout de photo ; en
            // StaleWhileRevalidate la liste servait la version périmée (vignette
            // manquante) jusqu'à une 2e visite — un F5 « corrigeait ». Repli
            // cache rapide → bibliothèque toujours parcourable hors-ligne.
            urlPattern: ({ url, sameOrigin }) => sameOrigin && url.pathname.startsWith('/api/recipes'),
            method: 'GET',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'api-recipes',
              networkTimeoutSeconds: 3,
              expiration: { maxEntries: 200, maxAgeSeconds: 30 * 24 * 60 * 60 },
              cacheableResponse: { statuses: [200] },
            },
          },
          {
            // Planning, foyer, nomenclatures, idées : réseau d'abord avec
            // repli rapide sur le cache → la semaine reste consultable hors-ligne.
            urlPattern: ({ url, sameOrigin }) =>
              sameOrigin && /^\/api\/(plans|members|household|nomenclatures|ideas)/.test(url.pathname),
            method: 'GET',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'api-misc',
              networkTimeoutSeconds: 3,
              expiration: { maxAgeSeconds: 7 * 24 * 60 * 60 },
              cacheableResponse: { statuses: [200] },
            },
          },
          {
            // Photos de plats : cache d'abord (contenu immuable par URL).
            urlPattern: ({ url, sameOrigin }) => sameOrigin && url.pathname.startsWith('/media/'),
            method: 'GET',
            handler: 'CacheFirst',
            options: {
              cacheName: 'media',
              expiration: { maxEntries: 150, maxAgeSeconds: 60 * 24 * 60 * 60 },
              cacheableResponse: { statuses: [200] },
            },
          },
        ],
      },
    }),
  ],
  server: {
    // Écoute sur toutes les interfaces (localhost + IP locale) pour tester
    // depuis un smartphone sur le même réseau.
    host: true,
    proxy: {
      '/api': backend,
      '/media': backend,
    },
  },
  // `vite preview` = banc de test de la PWA (le service worker ne tourne que
  // sur le build) : même proxy que le dev pour une app fonctionnelle.
  preview: {
    host: true,
    proxy: {
      '/api': backend,
      '/media': backend,
    },
  },
});
