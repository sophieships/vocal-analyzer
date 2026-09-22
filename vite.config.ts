import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { createHash } from "node:crypto";
import { relative, resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { buildSync } from "esbuild";

const source = resolve(import.meta.dirname, "src/vocal_analyzer/web/static");
const apiTarget = process.env.VOCAL_ANALYZER_API_URL || "http://127.0.0.1:8642";
const publicDir = resolve(import.meta.dirname, "node_modules/.cache/vocal-public");
const pyodideLoader = resolve(import.meta.dirname, "web/app/worker/runtime.ts");

// Copy static PWA assets and icons into the release.
rmSync(publicDir, { recursive: true, force: true });
mkdirSync(publicDir, { recursive: true });
for (const name of [
  "manifest.json", "favicon.svg", "favicon.ico", "apple-touch-icon.png",
  "icon-192.png", "icon-512.png", "icon-maskable-512.png", "vendor",
]) {
  cpSync(resolve(source, name), resolve(publicDir, name), { recursive: true });
}

buildSync({
  entryPoints: [resolve(import.meta.dirname, "web/app/theme-init.ts")],
  outfile: resolve(publicDir, "theme.js"),
  bundle: true,
  format: "iife",
  target: "es2022",
  minify: true,
});

function shellManifest(): Plugin {
  // The mode the application code was built with (application/bootstrap.ts), recorded so that
  // release assembly can reject a build that would call a server API.
  let applicationMode = "http";
  return {
    name: "vocal-shell-manifest",
    enforce: "post",
    configResolved(config) {
      applicationMode = config.env.VITE_APPLICATION_MODE ?? applicationMode;
    },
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
      const files = names.map((name) => {
        const bytes = Buffer.from(contents.get(name)!);
        const sha256 = createHash("sha256").update(bytes).digest("hex");
        if (name !== "package-service-worker.js") {
          hash.update(name + "\0" + sha256 + "\0");
        }
        return { path: "/" + name, sha256, size_bytes: bytes.byteLength };
      });
      this.emitFile({
        type: "asset",
        fileName: "shell-manifest.json",
        source: JSON.stringify({ version: hash.digest("hex"), applicationMode, files }),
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
        // Workers that load Pyodide go to their own directory. The release serves that
        // directory with a Content-Security-Policy that allows the eval Pyodide needs.
        entryFileNames: (chunk) => chunk.name === "service-worker" ? "package-service-worker.js"
          : chunk.moduleIds.includes(pyodideLoader) ? "assets/pyodide-worker/[name]-[hash].js"
            : "assets/[name]-[hash].js",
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
