// Canned API responses shared by the full-shell jsdom harnesses (render.mjs,
// surface_render.mjs, practice_watcher.mjs). The application validates every
// response against web/app/application/schema.json, so these bodies must stay
// valid instances of the contracts they answer for.

// Ordered [pattern, bodyKey] pairs; the first match wins. /similarity-trajectory
// must precede the looser /sessions pattern.
export const BOOT_ROUTES = [
  [/\/api\/v1\/jobs\?status=active/, 'activeJobs'],
  [/\/api\/v1\/config/, 'config'],
  [/\/api\/v1\/docs-links/, 'docsLinks'],
  [/\/api\/v1\/practice-records/, 'practiceRecords'],
  [/\/api\/v1\/sessions\/similarity-trajectory/, 'similarityTrajectory'],
  [/\/api\/v1\/targets/, 'sessions'],
  [/\/api\/v1\/sessions/, 'sessions'],
  [/\/api\/v1\/references/, 'references'],
  [/\/api\/v1\/preferences/, 'preferences'],
  [/\/api\/v1\/profiles/, 'profiles'],
  [/\/api\/v1\/exercises/, 'exercises'],
  [/\/api\/v1\/profiles/, 'profiles'],
  [/\/api\/v1\/ui\/catalog/, 'uiCatalog'],
];

// Fresh bodies per call, so a scenario can replace any key without affecting
// the next scenario.
export function defaultBootBodies() {
  return {
    activeJobs: { items: [] },
    config: {
      analysis_settings: {},
      capabilities: {},
      goal_profile: 'feminine_reference',
      goal_profile_chosen: true,
      show_classification: true,
      supported_backends: [],
      supported_models: [],
      whisper_backend: 'auto',
      whisper_model: 'tiny',
    },
    docsLinks: {},
    sessions: {
      items: [],
      next_cursor: null,
      near_margins: { pitch: 1.0, resonance: 0.5, expressiveness: 0.5 },
      target_directions: {},
      targets: {
        pitch: { low: 165, high: 255 },
        resonance: { low: 1175, high: 1300 },
      },
    },
    similarityTrajectory: { reference: null, points: [], unavailable_session_count: 0 },
    references: { references: [] },
    practiceRecords: { items: [], deleted_ids: [] },
    preferences: {
      schema_version: 2,
      target_overrides: {},
      layout: {},
      display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
    },
    profiles: {
      default_profile: 'feminine_reference',
      profiles: [
        {
          key: 'feminine_reference',
          display_name: 'Feminine reference',
          description: '',
          target_labels: {},
          classify_metrics: [],
          target_directions: {},
          target_bands: { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1300 } },
        },
        {
          key: 'custom_tracking_only',
          display_name: 'Tracking only',
          description: '',
          target_labels: {},
          classify_metrics: [],
          target_directions: {},
          target_bands: {},
        },
      ],
    },
    exercises: {
      items: [],
      profile: { history_count: 0, pitch_anchor_hz: 200, pitch_low_hz: 165, pitch_high_hz: 255 },
      // The server always sends a plan with at least one stage; Practice
      // warns about a plan without stages.
      session_plan: {
        schema_version: 'session-plan-v1',
        plan_id: 'guided-balanced',
        title: 'Balanced',
        rationale: '',
        stages: [
          { exercise_id: 'pitch-glide', stage_kind: 'drill', title: 'Drill', duration_s: 60 },
        ],
      },
    },
    uiCatalog: { fields: [], surfaces: [] },
    // The built-in profiles as GET /api/v1/profiles serves them.
    profiles: {
      default_profile: 'custom_tracking_only',
      profiles: [
        referenceProfile('feminine', 'up', [165, 255], [1175, 1300]),
        referenceProfile('masculine', 'down', [90, 155], [990, 1100]),
        referenceProfile('androgynous', 'center', [145, 175], [1100, 1175]),
        {
          key: 'custom_tracking_only',
          display_name: 'Tracking only',
          description: 'Raw measurements.',
          target_labels: {},
          classify_metrics: [],
          target_bands: {},
          target_directions: {},
        },
      ],
    },
  };
}

function referenceProfile(label, direction, pitch, resonance) {
  return {
    key: `${label}_reference`,
    display_name: `${label[0].toUpperCase()}${label.slice(1)} reference`,
    description: 'Overlay targets.',
    classify_metrics: ['pitch', 'resonance'],
    target_labels: { pitch: label, resonance: label, expressiveness: label },
    target_bands: {
      pitch: { low: pitch[0], high: pitch[1] },
      resonance: { low: resonance[0], high: resonance[1] },
      expressiveness: { low: 3.0, high: 6.0 },
    },
    target_directions: { pitch: direction, resonance: direction, expressiveness: 'center' },
  };
}

export function bootBodyKey(url) {
  const route = BOOT_ROUTES.find(([pattern]) => pattern.test(url));
  return route ? route[1] : null;
}

export function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

// jsdom has no Fetch API classes. The application's fetch wrapper checks
// `input instanceof Request`, and the stubs answer with Node's Response, so
// expose Node's classes on the window before the application script runs.
export function installFetchClasses(window) {
  Object.assign(window, { Request, Response, Headers });
}
