// Copy the self-hosted font files we use out of the @fontsource packages and
// into the served static dir. The woff2 files are committed (like the CSS
// bundle) so `make dev-serve` stays buildless; this script only re-runs when
// the font set changes. Keep the weight list in sync with the @font-face
// rules in web/ui-src/input.css.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, fileURLToPath } from "node:path";
import { join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const dest = join(root, "src", "vocal_analyzer", "web", "static", "fonts");
mkdirSync(dest, { recursive: true });

const fonts = [
  ["@fontsource/archivo", "archivo", [400, 500, 600, 700, 800]],
  ["@fontsource/martian-mono", "martian-mono", [400, 500, 600, 700]],
];

let copied = 0;
for (const [pkg, slug, weights] of fonts) {
  for (const weight of weights) {
    const file = `${slug}-latin-${weight}-normal.woff2`;
    const src = join(root, "node_modules", pkg, "files", file);
    copyFileSync(src, join(dest, file));
    copied += 1;
  }
}
console.log(`copied ${copied} font files into ${dest}`);
