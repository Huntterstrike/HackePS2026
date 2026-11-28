import { defineConfig } from 'vite';

export default defineConfig({
  // JSX sin tener que importar React en cada componente.
  esbuild: { jsx: 'automatic' },
  server: {
    host: true,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  preview: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
});
