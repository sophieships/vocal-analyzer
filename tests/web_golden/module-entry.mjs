import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const root = fileURLToPath(new URL("../../", import.meta.url));
export async function bundleModule(entryPoint, globalName) {
  const result = await build({
    entryPoints: [resolve(root, entryPoint)],
    bundle: true,
    format: "iife",
    globalName,
    write: false,
    target: "es2022",
    define: {"import.meta.env.VITE_APPLICATION_MODE": '"http"'},
    plugins: [{
      name: "fixture-worker-url",
      setup(builder) {
        builder.onResolve({filter: /\?worker&url$/}, args => ({path: args.path, namespace: "fixture-worker"}));
        builder.onLoad({filter: /.*/, namespace: "fixture-worker"}, () => ({
          contents: 'export default "/__fixture-worker.js";', loader: "js",
        }));
      },
    }],
  });
  return Buffer.from(result.outputFiles[0].contents);
}

let bundle;
let theme;

// jsdom executes classic scripts; esbuild evaluates the real module graph in
// that environment while the browser smoke exercises Vite's production output.
export function appHtml() {
  return readFileSync(resolve(root, "src/vocal_analyzer/web/static/index.html"), "utf8")
    .replace('type="module" src="../../../../web/app/main.ts"', 'defer src="__app-entry.js"')
    .replace('src="/theme.js"', 'src="theme.js"')
    .replace('src="/vendor/chart.umd.js"', 'src="vendor/chart.umd.js"');
}

export function appScript(url) {
  if (url.endsWith("/theme.js")) return theme ??= bundleModule("web/app/theme-init.ts");
  if (!url.endsWith("/__app-entry.js")) return undefined;
  return bundle ??= bundleModule("tests/web_golden/app-entry.ts", "vaTestModules");
}
