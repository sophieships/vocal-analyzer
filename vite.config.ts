import {
  cpSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { createHash } from 'node:crypto';
import { relative, resolve, sep } from 'node:path';
import { defaultClientConditions, defineConfig, type Plugin } from 'vite';
import { buildSync } from 'esbuild';

const source = resolve(import.meta.dirname, 'src/vocal_analyzer/web/static');
const apiTarget = process.env.VOCAL_ANALYZER_API_URL || 'http://127.0.0.1:8642';
const publicDir = resolve(import.meta.dirname, 'node_modules/.cache/vocal-public');
const pyodideLoader = resolve(import.meta.dirname, 'web/app/worker/runtime.ts');
const speakerWorker = resolve(import.meta.dirname, 'web/app/inference/speaker.worker.ts');

// Copy static PWA assets, icons and third-party license texts into the release.
rmSync(publicDir, { recursive: true, force: true });
mkdirSync(publicDir, { recursive: true });
for (const name of [
  'manifest.json',
  'favicon.svg',
  'favicon.ico',
  'apple-touch-icon.png',
  'icon-192.png',
  'icon-512.png',
  'icon-maskable-512.png',
  'licenses',
]) {
  cpSync(resolve(source, name), resolve(publicDir, name), { recursive: true });
}
// The sample recording is a modified CMU ARCTIC recording, so the data notices that mark the
// change travel with it. The release's Sources page requires and links this copy.
cpSync(
  resolve(import.meta.dirname, 'DATA-NOTICES.md'),
  resolve(publicDir, 'licenses/DATA-NOTICES.md')
);

if (process.env.VITE_APPLICATION_MODE !== 'browser') {
  const redoc = resolve(import.meta.dirname, 'node_modules/redoc');
  const docsAssets = resolve(publicDir, 'api-docs');
  let bundle = readFileSync(resolve(redoc, 'bundles/redoc.standalone.js'), 'utf8');
  mkdirSync(docsAssets);
  // The collapsed sidebar shows the small logo and the expanded one the full logo.
  for (const [logo, copy] of [
    ['logo-mini.svg', 'redoc-logo.svg'],
    ['logo-mini-full.svg', 'redoc-logo-full.svg'],
  ]) {
    const remote = `https://cdn.redoc.ly/redoc/${logo}`;
    if (!bundle.includes(remote)) throw new Error(`The ReDoc bundle no longer loads ${remote}`);
    bundle = bundle.replaceAll(remote, `../api-docs/${logo}`);
    cpSync(resolve(source, copy), resolve(docsAssets, logo));
  }
  writeFileSync(resolve(docsAssets, 'redoc.standalone.js'), bundle);
  cpSync(resolve(redoc, 'LICENSE'), resolve(docsAssets, 'LICENSE.txt'));
}

buildSync({
  entryPoints: [resolve(import.meta.dirname, 'web/app/theme-init.ts')],
  outfile: resolve(publicDir, 'theme.js'),
  bundle: true,
  format: 'iife',
  target: 'es2022',
  minify: true,
});

// The user guide and the browser version's Sources page are generated outside this build, so
// they read the app's tokens and sans face from fixed paths: /guide.css and the font file it names.
buildSync({
  entryPoints: [resolve(import.meta.dirname, 'web/ui-src/guide.css')],
  outfile: resolve(publicDir, 'guide.css'),
  bundle: true,
  external: ['/fonts/*'],
  minify: true,
});
mkdirSync(resolve(publicDir, 'fonts'));
cpSync(
  resolve(source, 'fonts/atkinson-hyperlegible-next-latin-wght-normal.woff2'),
  resolve(publicDir, 'fonts/atkinson-hyperlegible-next-latin-wght-normal.woff2')
);

function shellManifest(): Plugin {
  // The mode the application code was built with (application/bootstrap.ts), recorded so that
  // release assembly can reject a build that would call a server API.
  let applicationMode = 'http';
  return {
    name: 'vocal-shell-manifest',
    enforce: 'post',
    configResolved(config) {
      applicationMode = config.env.VITE_APPLICATION_MODE ?? applicationMode;
    },
    generateBundle(_options, bundle) {
      const contents = new Map<string, string | Uint8Array>();
      for (const output of Object.values(bundle)) {
        contents.set(output.fileName, output.type === 'chunk' ? output.code : output.source);
      }
      const collectPublic = (directory: string): void => {
        for (const entry of readdirSync(directory, { withFileTypes: true })) {
          const path = resolve(directory, entry.name);
          if (entry.isDirectory()) collectPublic(path);
          else contents.set(relative(publicDir, path), readFileSync(path));
        }
      };
      collectPublic(publicDir);
      const names = [...contents.keys()].sort();
      const hash = createHash('sha256');
      const files = names.map((name) => {
        const bytes = Buffer.from(contents.get(name)!);
        const sha256 = createHash('sha256').update(bytes).digest('hex');
        if (name !== 'package-service-worker.js') {
          hash.update(name + '\0' + sha256 + '\0');
        }
        return { path: '/' + name, sha256, size_bytes: bytes.byteLength };
      });
      this.emitFile({
        type: 'asset',
        fileName: 'shell-manifest.json',
        source: JSON.stringify({ version: hash.digest('hex'), applicationMode, files }),
      });
    },
  };
}

// Files and directories whose contents determine the bundle, relative to the
// repository root. The server compares them with the recorded hashes at
// startup in a source checkout and refuses to serve a bundle built from
// different sources (vocal_analyzer.web.frontend_bundle).
const bundleInputs = [
  'DATA-NOTICES.md',
  'package-lock.json',
  'vite.config.ts',
  'web/app',
  'web/ui-src',
  'web/vocal-core',
  'src/vocal_analyzer/web/static',
];

function hashInputs(): Record<string, string> {
  const files: Record<string, string> = {};
  const visit = (path: string): void => {
    if (statSync(path).isDirectory()) {
      for (const entry of readdirSync(path)) {
        if (!entry.startsWith('.')) visit(resolve(path, entry));
      }
      return;
    }
    const name = relative(import.meta.dirname, path)
      .split(sep)
      .join('/');
    files[name] = createHash('sha256').update(readFileSync(path)).digest('hex');
  };
  for (const input of bundleInputs) visit(resolve(import.meta.dirname, input));
  return files;
}

function sourceFingerprint(): Plugin {
  let files: Record<string, string> = {};
  return {
    name: 'vocal-source-fingerprint',
    apply: 'build',
    buildStart() {
      files = hashInputs();
    },
    writeBundle(options) {
      writeFileSync(
        resolve(options.dir!, 'build-sources.json'),
        JSON.stringify({ inputs: bundleInputs, files })
      );
    },
  };
}

export default defineConfig({
  root: source,
  base: '/',
  publicDir,
  // Only the native server checks the fingerprint; the static browser release
  // would publish repository paths for nothing.
  plugins: [
    shellManifest(),
    ...(process.env.VITE_APPLICATION_MODE === 'browser' ? [] : [sourceFingerprint()]),
  ],
  resolve: {
    // ONNX Runtime's default build embeds its WebAssembly loader and makes Vite emit the 12 MB
    // runtime WebAssembly into the shell. The speaker worker instead receives both files from the
    // installed speaker package (web/app/inference/speaker.worker.ts).
    conditions: ['onnxruntime-web-use-extern-wasm', ...defaultClientConditions],
  },
  worker: {
    format: 'es',
    rolldownOptions: {
      treeshake: {
        // Generated validators initialize module-local state. Workers that only
        // import ApplicationError can omit them.
        moduleSideEffects: [
          { test: /\/web\/app\/application\/validators\.js$/, sideEffects: false },
        ],
      },
      output: {
        // Workers that load Pyodide, and the ONNX Runtime speaker worker, go to their own
        // directories. The release serves each directory with a Content-Security-Policy that
        // allows what its worker evaluates (web/deploy/headers.mjs).
        entryFileNames: (chunk) =>
          chunk.name === 'service-worker'
            ? 'package-service-worker.js'
            : chunk.moduleIds.includes(pyodideLoader)
              ? 'assets/pyodide-worker/[name]-[hash].js'
              : chunk.moduleIds.includes(speakerWorker)
                ? 'assets/speaker-worker/[name]-[hash].js'
                : 'assets/[name]-[hash].js',
      },
    },
  },
  build: {
    outDir: '../build',
    emptyOutDir: true,
    assetsInlineLimit: 0,
    rolldownOptions: {
      output: {
        // The benchmark page loads Chart.js on demand; a fixed name lets the browser tests
        // find that request.
        chunkFileNames: (chunk) =>
          chunk.moduleIds.some((id) => id.includes('/node_modules/chart.js/'))
            ? 'assets/chart-[hash].js'
            : 'assets/[name]-[hash].js',
      },
    },
  },
  server: {
    proxy: { '/api': { target: apiTarget, ws: true }, '/docs': apiTarget },
  },
});
