import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const root = fileURLToPath(new URL('../../', import.meta.url));

// Bundle a module graph into a classic script that assigns its exports to
// `globalName`, the form jsdom's runScripts executes. `entry` is a path
// relative to the repository root, or `{contents}` for an inline module whose
// imports resolve from the repository root. `mode` is the build, http (installed) by default.
export async function bundleModule(entry, globalName, { mode = 'http' } = {}) {
  const input =
    typeof entry === 'string'
      ? { entryPoints: [resolve(root, entry)] }
      : { stdin: { contents: entry.contents, resolveDir: root } };
  const result = await build({
    ...input,
    bundle: true,
    format: 'iife',
    globalName,
    write: false,
    target: 'es2022',
    // A classic script has no import.meta. Worker entry URLs resolve against
    // the page instead; jsdom has no Worker, so nothing loads them.
    define: {
      'import.meta.env.VITE_APPLICATION_MODE': JSON.stringify(mode),
      'import.meta.url': 'location.href',
    },
    plugins: [
      {
        name: 'fixture-worker-url',
        setup(builder) {
          builder.onResolve({ filter: /\?(?:worker&)?url$/ }, (args) => ({
            path: args.path,
            namespace: 'fixture-worker',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'fixture-worker' }, () => ({
            contents: 'export default "/__fixture-worker.js";',
            loader: 'js',
          }));
        },
      },
      {
        // jsdom has no canvas, so the benchmark charts get a Chart.js that draws nothing.
        name: 'chart-stub',
        setup(builder) {
          builder.onResolve({ filter: /^chart\.js\/auto$/ }, (args) => ({
            path: args.path,
            namespace: 'chart-stub',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'chart-stub' }, () => ({
            contents: 'export default class ChartStub { update() {} destroy() {} }',
            loader: 'js',
          }));
        },
      },
    ],
  });
  return Buffer.from(result.outputFiles[0].contents);
}

let bundle;
let theme;

// jsdom executes classic scripts; esbuild evaluates the real module graph in
// that environment while the browser smoke exercises Vite's production output.
export function appHtml() {
  return readFileSync(resolve(root, 'src/vocal_analyzer/web/static/index.html'), 'utf8')
    .replace('type="module" src="../../../../web/app/main.ts"', 'defer src="__app-entry.js"')
    .replace('src="/theme.js"', 'src="theme.js"');
}

export function appScript(url) {
  if (url.endsWith('/theme.js')) return (theme ??= bundleModule('web/app/theme-init.ts'));
  if (!url.endsWith('/__app-entry.js')) return undefined;
  return (bundle ??= bundleModule('tests/web_golden/app-entry.ts', 'vaTestModules'));
}
