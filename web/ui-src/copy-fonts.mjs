// Copy the self-hosted font files we use out of the @fontsource packages and
// into the served static dir. The woff2 files are committed (like the CSS
// bundle) so `make dev-serve` stays buildless; this script only re-runs when
// the font set changes. Keep the weight list in sync with the @font-face
// rules in web/ui-src/input.css.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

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
    try {
      copyFileSync(src, join(dest, file));
    } catch (err) {
      // Re-throw with actionable context so the build still fails loudly
      // (non-zero exit, never a silently-partial font set) but the reason is
      // obvious: missing install vs. a weight @fontsource doesn't publish.
      throw new Error(
        `Failed to copy font ${file} from ${pkg}: ${err.message}. ` +
          "Run `make web-install` first, and confirm the weight list here " +
          "matches what the package ships.",
        { cause: err },
      );
    }
    copied += 1;
  }
}
console.log(`copied ${copied} font files into ${dest}`);
