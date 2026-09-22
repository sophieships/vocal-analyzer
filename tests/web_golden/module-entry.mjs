import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSync } from "esbuild";

const root = fileURLToPath(new URL("../../", import.meta.url));
const bundle = buildSync({
  entryPoints: [resolve(root, "web/app/main.ts")],
  bundle: true,
  format: "iife",
  write: false,
  target: "es2022",
}).outputFiles[0].contents;

// jsdom executes classic scripts; esbuild evaluates the real module graph in
// that environment while the browser smoke exercises Vite's production output.
export function appHtml() {
  return readFileSync(resolve(root, "src/vocal_analyzer/web/static/index.html"), "utf8")
    .replace('type="module" src="../../../../web/app/main.ts"', 'defer src="__app-entry.js"')
    .replace('src="/theme.js"', 'src="theme.js"')
    .replace('src="/vendor/chart.umd.js"', 'src="vendor/chart.umd.js"');
}

export function appScript(url) {
  return url.endsWith("/__app-entry.js") ? Buffer.from(bundle) : undefined;
}
