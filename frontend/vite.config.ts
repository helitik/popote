import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Cible du backend en dev (surchargée via BACKEND_URL, ex. pour les tests).
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/media': backend,
    },
  },
});
