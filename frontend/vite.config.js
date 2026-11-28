import { defineConfig } from 'vite';

export default defineConfig({
  // JSX sin tener que importar React en cada componente.
  esbuild: { jsx: 'automatic' },
  // Un único .env en la raíz del repo; al navegador solo llegan las variables VITE_*.
  envDir: '..',
  server: {
    host: true,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  preview: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
});
