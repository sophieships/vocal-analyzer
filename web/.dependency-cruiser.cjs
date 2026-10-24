// TypeScript layering for web/app (ADR 0002). `make fitness` runs it from the repo root with
// --ignore-known web/.dependency-cruiser-known-violations.json, the edges that break a rule on
// main today, and then checks that the file still equals the current violations, so a new
// violation fails and the PR that fixes one must delete its entry. ADR 0006 explains the
// mechanism; until it lands in docs/adr/, it is at
// <agent notes>
//
// Layers, bottom to top:
//   application/ kernel (contracts, generated types, validators, targets, headlines, catalog)
//   shared/      leaf utilities (dom-helpers, device-logic, web-locks, auth-fetch; to be created)
//   packages/    runtime install and cache
//   storage/     durable formats (IndexedDB, OPFS, .vab)
//   worker/      the acoustic worker and live capture
//   inference/   speaker and transcription inference on top of the worker
//   adapters     application/{http,browser,browser-bootstrap,device}.ts (to move to adapters/)
//   views        studio/, practice/, and the root *.ts files
// Every direction rule applies to runtime imports only: a type-only import may point upward.
// no-circular is runtime-only too; madge (the metrics ratchet) also counts type-only cycles.
const TYPE_ONLY_EXEMPT = { dependencyTypesNot: ['type-only'] };
const KERNEL = '^web/app/application/(?!(browser|browser-bootstrap|device|http)\\.ts$)';
const ADAPTERS = '^web/app/application/(browser|browser-bootstrap|device|http)\\.ts$';
function below(...folders) {
  return '^web/app/(' + folders.join('|') + ')/';
}
module.exports = {
  forbidden: [
    {
      name: 'no-circular',
      severity: 'error',
      comment: 'No runtime import cycle. On main: home.ts <-> studio/app.ts.',
      from: {},
      to: { circular: true, viaOnly: { dependencyTypesNot: ['type-only'] } },
    },
    {
      name: 'application-kernel-is-a-leaf',
      severity: 'error',
      comment: 'The kernel imports nothing outside application/ (the catalog, contracts and generated code).',
      from: { path: KERNEL },
      to: { path: '^web/app/', pathNot: '^web/app/application/', ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'shared-is-a-leaf',
      severity: 'error',
      comment: 'shared/ utilities import the kernel only.',
      from: { path: '^web/app/shared/' },
      to: { path: '^web/app/', pathNot: '^web/app/(application|shared)/', ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'packages-imports-below-only',
      severity: 'error',
      comment: 'packages/ imports the kernel and shared/ only.',
      from: { path: '^web/app/packages/' },
      to: { path: '^web/app/', pathNot: below('application', 'shared', 'packages'), ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'storage-imports-below-only',
      severity: 'error',
      comment: 'storage/ owns the durable formats; it imports the kernel, shared/ and packages/ only.',
      from: { path: '^web/app/storage/' },
      to: { path: '^web/app/', pathNot: below('application', 'shared', 'packages', 'storage'), ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'worker-imports-below-only',
      severity: 'error',
      comment: 'Worker code runs without a DOM or UI state; it imports the kernel, shared/, packages/ and storage/ only.',
      from: { path: '^web/app/worker/' },
      to: { path: '^web/app/', pathNot: below('application', 'shared', 'packages', 'storage', 'worker'), ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'inference-imports-below-only',
      severity: 'error',
      comment: 'inference/ sits on the worker; it imports nothing from the adapters or the views.',
      from: { path: '^web/app/inference/' },
      to: { path: '^web/app/', pathNot: below('application', 'shared', 'packages', 'storage', 'worker', 'inference'), ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'platform-imports-no-adapters',
      severity: 'error',
      comment: 'packages/, storage/, worker/ and inference/ never import the adapters that compose them.',
      from: { path: below('packages', 'storage', 'worker', 'inference') },
      to: { path: ADAPTERS, ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'adapters-import-no-views',
      severity: 'error',
      comment: 'The adapters compose the platform; the views compose the adapters, never the reverse.',
      from: { path: ADAPTERS },
      to: { path: '^web/app/(practice|studio)/|^web/app/[^/]+\\.ts$', pathNot: '^web/app/(application|shared)/', ...TYPE_ONLY_EXEMPT },
    },
  ],
  options: {
    doNotFollow: { path: 'node_modules' },
    tsPreCompilationDeps: true,
    tsConfig: { fileName: 'tsconfig.json' },
    exclude: { path: '\\.d\\.ts$|/generated\\.d\\.ts$' },
    reporterOptions: { text: { highlightFocused: true } },
  },
};
