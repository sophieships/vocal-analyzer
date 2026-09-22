import { cpSync, mkdirSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";

const source = resolve(import.meta.dirname, "src/vocal_analyzer/web/static");
const apiTarget = process.env.VOCAL_ANALYZER_API_URL || "http://127.0.0.1:8642";
const publicDir = resolve(import.meta.dirname, "node_modules/.cache/vocal-public");

// Keep the PWA, AudioWorklet and classic pre-paint scripts at their public URLs.
rmSync(publicDir, { recursive: true, force: true });
mkdirSync(publicDir, { recursive: true });
for (const name of [
  "theme.js", "sw.js", "sw-logic.js", "mic-capture-worklet.js",
  "manifest.json", "favicon.svg", "favicon.ico", "apple-touch-icon.png",
  "icon-192.png", "icon-512.png", "icon-maskable-512.png", "vendor",
]) {
  cpSync(resolve(source, name), resolve(publicDir, name), { recursive: true });
}

export default defineConfig({
  root: source,
  base: "/",
  publicDir,
  build: {
    outDir: "../build",
    emptyOutDir: true,
    assetsInlineLimit: 0,
  },
  server: {
    proxy: { "/api": { target: apiTarget, ws: true }, "/docs": apiTarget },
  },
});
