import { resolve } from 'node:path';
import { defineConfig } from 'vite';

const repository = resolve(import.meta.dirname, '../../..');

// Serves the prototypes with the app's own components, tokens and measuring core.
// Nothing here is part of the app's build.
export default defineConfig({
  root: import.meta.dirname,
  // The stylesheets name their fonts from the site's root, as the app serves them.
  publicDir: resolve(repository, 'src/vocal_analyzer/web/static'),
  server: {
    host: '127.0.0.1',
    port: 5199,
    strictPort: true,
    hmr: false,
    fs: { allow: [repository] },
  },
});
