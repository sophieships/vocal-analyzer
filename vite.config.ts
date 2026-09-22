import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { createHash } from "node:crypto";
import { relative, resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";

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

function shellManifest(): Plugin {
  return {
    name: "vocal-shell-manifest",
    enforce: "post",
    generateBundle(_options, bundle) {
      const contents = new Map<string, string | Uint8Array>();
      for (const output of Object.values(bundle)) {
        contents.set(output.fileName, output.type === "chunk" ? output.code : output.source);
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
      const hash = createHash("sha256");
      for (const name of names) {
        hash.update(name + "\0");
        hash.update(createHash("sha256").update(contents.get(name)!).digest());
      }
      this.emitFile({
        type: "asset",
        fileName: "shell-manifest.json",
        source: JSON.stringify({ version: hash.digest("hex"), files: names.map((name) => "/" + name) }),
      });
    },
  };
}

export default defineConfig({
  root: source,
  base: "/",
  publicDir,
  plugins: [shellManifest()],
  worker: {
    format: "es",
    rollupOptions: {
      output: {
        entryFileNames: (chunk) => chunk.name === "service-worker"
          ? "package-service-worker.js" : "assets/[name]-[hash].js",
      },
    },
  },
  build: {
    outDir: "../build",
    emptyOutDir: true,
    assetsInlineLimit: 0,
  },
  server: {
    proxy: { "/api": { target: apiTarget, ws: true }, "/docs": apiTarget },
  },
});
