// The Pages _headers file that web/deploy/assemble.mjs writes into a release.
export const ACOUSTIC_WORKERS = 'assets/acoustic-worker';
// vite.config.ts emits the speaker worker here. ONNX Runtime imports the package's verified
// runtime module from a blob: URL (inference/speaker.worker.ts); it evaluates no generated code.
export const SPEAKER_WORKERS = 'assets/speaker-worker';
const SPEAKER_WORKER_POLICY =
  "default-src 'self'; script-src 'self' blob: 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'";
export function pagesHeaders(runtimeBase, previousBase) {
  return `/*
  Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'none'
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Embedder-Policy: require-corp
  Cross-Origin-Resource-Policy: same-origin
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: microphone=(self), camera=(), geolocation=()
/
  Cache-Control: no-cache
/index.html
  Cache-Control: no-cache
/release.json
  Cache-Control: no-cache
/delivery.json
  Cache-Control: no-cache
/revoked-releases.json
  Cache-Control: no-cache
/docs/*
  Cache-Control: no-cache
/sources
  Cache-Control: no-cache
/sources.html
  Cache-Control: no-cache
/sources.js
  Cache-Control: no-cache
/package-service-worker.js
  Cache-Control: no-cache
/shell-manifest.json
  Cache-Control: no-cache
/assets/*
  Cache-Control: public, max-age=31536000, immutable
/runtime/*
  Cache-Control: public, max-age=31536000, immutable
/sources/*
  Cache-Control: public, max-age=31536000, immutable
/models/*
  Cache-Control: public, max-age=31536000, immutable
/${SPEAKER_WORKERS}/*
  ! Content-Security-Policy
  Content-Security-Policy: ${SPEAKER_WORKER_POLICY}
/*.wasm
  Content-Type: application/wasm
/licenses/*
  Content-Type: text/plain; charset=utf-8
/${runtimeBase}/NOTICES.md
  Content-Type: text/plain; charset=utf-8
/${runtimeBase}/LICENSES/*
  Content-Type: text/plain; charset=utf-8
${
  previousBase
    ? `/${previousBase}/NOTICES.md
  Content-Type: text/plain; charset=utf-8
/${previousBase}/LICENSES/*
  Content-Type: text/plain; charset=utf-8
`
    : ''
}https://:project.pages.dev/*
  X-Robots-Tag: noindex
https://:version.:project.pages.dev/*
  X-Robots-Tag: noindex
`;
}
