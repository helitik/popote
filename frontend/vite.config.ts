import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Cible du backend en dev (surchargée via BACKEND_URL, ex. pour les tests).
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    // Écoute sur toutes les interfaces (localhost + IP locale) pour tester
    // depuis un smartphone sur le même réseau.
    host: true,
    proxy: {
      '/api': backend,
      '/media': backend,
    },
  },
});
