// TypeScript layering for web/app (ADR 0002). `make fitness` runs it from the repo root, and
// any violation fails. docs/adr/0006-fitness-functions-in-ci.md explains the mechanism.
//
// Layers, bottom to top:
//   application/ kernel (contracts, generated types, validators, targets, headlines, catalog)
//   shared/      leaf utilities (dom-helpers, web-locks, auth-fetch)
//   packages/    runtime install and cache
//   storage/     durable formats (IndexedDB, OPFS, .vab)
//   worker/      the acoustic worker and live capture
//   inference/   speaker and transcription inference on top of the worker
//   adapters     application/{bootstrap,browser,browser-bootstrap,device,http}.ts and adapters/;
//                the composition roots count as adapters. adapters-import-no-views is their rule.
//   components/  the UI components; they import shared/ and kernel types only
//   views        studio/, practice/, and the root *.ts files. The Practice views (practice/,
//                practice.ts, practice-logic.ts) name nothing from the platform folders, types included.
// Every direction rule applies to runtime imports only: a type-only import may point upward.
// no-circular is runtime-only too; madge (the metrics ratchet) also counts type-only cycles.
const TYPE_ONLY_EXEMPT = { dependencyTypesNot: ['type-only'] };
const ADAPTER_FILES = '(bootstrap|browser|browser-bootstrap|device|http)\\.ts$';
const KERNEL = '^web/app/application/(?!' + ADAPTER_FILES + ')';
const ADAPTERS = '^web/app/application/' + ADAPTER_FILES + '|^web/app/adapters/';
const PRACTICE_VIEWS = '^web/app/practice/|^web/app/practice(-logic)?\\.ts$';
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
      comment:
        'The kernel imports only the kernel: nothing outside application/ and none of the adapters in it.',
      from: { path: KERNEL },
      to: { path: '^web/app/(?!application/)|' + ADAPTERS, ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'shared-is-a-leaf',
      severity: 'error',
      comment: 'shared/ utilities import the kernel only, never the adapters in application/.',
      from: { path: '^web/app/shared/' },
      to: { path: '^web/app/(?!(application|shared)/)|' + ADAPTERS, ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'packages-imports-below-only',
      severity: 'error',
      comment: 'packages/ imports the kernel and shared/ only.',
      from: { path: '^web/app/packages/' },
      to: {
        path: '^web/app/',
        pathNot: below('application', 'shared', 'packages'),
        ...TYPE_ONLY_EXEMPT,
      },
    },
    {
      name: 'storage-imports-below-only',
      severity: 'error',
      comment:
        'storage/ owns the durable formats; it imports the kernel, shared/ and packages/ only.',
      from: { path: '^web/app/storage/' },
      to: {
        path: '^web/app/',
        pathNot: below('application', 'shared', 'packages', 'storage'),
        ...TYPE_ONLY_EXEMPT,
      },
    },
    {
      name: 'worker-imports-below-only',
      severity: 'error',
      comment:
        'Worker code runs without a DOM or UI state; it imports the kernel, shared/, packages/ and storage/ only.',
      from: { path: '^web/app/worker/' },
      to: {
        path: '^web/app/',
        pathNot: below('application', 'shared', 'packages', 'storage', 'worker'),
        ...TYPE_ONLY_EXEMPT,
      },
    },
    {
      name: 'inference-imports-below-only',
      severity: 'error',
      comment: 'inference/ sits on the worker; it imports nothing from the adapters or the views.',
      from: { path: '^web/app/inference/' },
      to: {
        path: '^web/app/',
        pathNot: below('application', 'shared', 'packages', 'storage', 'worker', 'inference'),
        ...TYPE_ONLY_EXEMPT,
      },
    },
    {
      name: 'platform-imports-no-adapters',
      severity: 'error',
      comment:
        'packages/, storage/, worker/ and inference/ never import the adapters that compose them.',
      from: { path: below('packages', 'storage', 'worker', 'inference') },
      to: { path: ADAPTERS, ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'components-import-shared-only',
      severity: 'error',
      comment:
        'A component is a function from props to an element: at run time it imports shared/ and other components only.',
      from: { path: '^web/app/components/' },
      to: { path: '^web/app/', pathNot: below('shared', 'components'), ...TYPE_ONLY_EXEMPT },
    },
    {
      name: 'components-take-kernel-types-only',
      severity: 'error',
      comment:
        'Types a component names come from the kernel, never from storage/, worker/, inference/, packages/, the adapters or the views.',
      from: { path: '^web/app/components/' },
      to: { path: '^web/app/', pathNot: below('application', 'shared', 'components') },
    },
    {
      name: 'components-take-no-adapter-types',
      severity: 'error',
      comment:
        'The adapters in application/ are not the kernel; a component names none of their types.',
      from: { path: '^web/app/components/' },
      to: { path: ADAPTERS },
    },
    {
      name: 'practice-views-import-no-platform',
      severity: 'error',
      comment:
        'A Practice view imports nothing from storage/, worker/, inference/ or packages/, type-only imports included: take data comes through application/ and practice-take-log.ts, and the types it names from the kernel.',
      from: { path: PRACTICE_VIEWS },
      to: { path: below('storage', 'worker', 'inference', 'packages') },
    },
    {
      name: 'adapters-import-no-views',
      severity: 'error',
      comment:
        'The adapters compose the platform; the views compose the adapters, never the reverse.',
      from: { path: ADAPTERS },
      to: {
        path: '^web/app/(practice|studio)/|^web/app/[^/]+\\.ts$',
        pathNot: '^web/app/(application|shared)/',
        ...TYPE_ONLY_EXEMPT,
      },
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
