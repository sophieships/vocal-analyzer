/*
 * Settings surface — everything that drives the other surfaces lives here.
 *
 * Renders into #settings-view:
 *   - Targets: a base-profile select (goal_profile) + editable target bands
 *     written as target_overrides on the chosen profile (decision #9). Only the
 *     metrics the effective profile actually composes are editable (pitch +
 *     formant dispersion); a tracking-only profile targets nothing.
 *   - Display: gender coding (show_classification), resonance unit, default zoom.
 *   - Transcription: persisted Whisper model/backend defaults. "Auto" resolves
 *     server-side to the fastest available backend for the current platform.
 *
 * goal_profile + show_classification + whisper defaults live in config.toml
 * (PUT /config); the target_overrides + display prefs live in preferences.json
 * (PATCH /preferences via the prefs store). The branchy math (validation,
 * clamp, diff) lives in settings-logic.js. DOM is built with
 * createElement/textContent (never innerHTML) to avoid XSS from
 * profile/preference strings (security hook).
 */
(function () {
  "use strict";

  var L = window.vaSettingsLogic;
  var api = window.apiClient;
  var prefs = window.vaPrefs;
  var view = document.getElementById("settings-view");
  if (!L || !api || !prefs || !view) {
    // A wiring regression (script order / failed earlier load) would otherwise
    // leave #settings a silent blank view — leave a breadcrumb instead.
    if (typeof console !== "undefined") {
      console.warn("Settings disabled: missing vaSettingsLogic / apiClient / vaPrefs / #settings-view.");
    }
    return;
  }

  var PROFILE_FALLBACK = "feminine_reference";
  var WHISPER_MODEL_FALLBACK = "small";
  var WHISPER_BACKEND_FALLBACK = "auto";

  // Presentation copy for the two editable, composable target metrics. The keys
  // match the effective-profile / target_overrides keys ("pitch", "resonance").
  var METRICS = [
    {
      key: "pitch",
      label: "Speaking pitch (median F0)",
      help: "Externally anchored to speaking-F0 perception research — the most validated lever.",
      vtl: false,
    },
    {
      key: "resonance",
      label: "Resonance — formant dispersion",
      help: "The canonical, vowel-independent resonance metric (Reby & McComb 2003). "
        + "Vocal-tract length (cm) is the same measurement; pick the unit under Display.",
      vtl: true,
    },
    {
      key: "expressiveness",
      label: "Expressiveness (pitch variation)",
      help: "Pitch standard deviation in semitones — how much your pitch moves while "
        + "speaking. No gendered reference range; the default is a typical "
        + "conversational span.",
      vtl: false,
    },
  ];

  function el(tag, opts) {
    var n = document.createElement(tag);
    opts = opts || {};
    if (opts.class) n.className = opts.class;
    if (opts.text != null) n.textContent = String(opts.text);
    if (opts.attrs) Object.keys(opts.attrs).forEach(function (k) { n.setAttribute(k, opts.attrs[k]); });
    if (opts.style) n.setAttribute("style", opts.style);
    if (opts.on) Object.keys(opts.on).forEach(function (e) { n.addEventListener(e, opts.on[e]); });
    (opts.children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  // ── state ──────────────────────────────────────────────────────────────────
  var state = {
    built: false,
    profiles: [],          // [{key, display_name, target_bands}]
    defaultProfile: PROFILE_FALLBACK,
    profileKey: PROFILE_FALLBACK,
    showClassification: true,
    whisperModel: WHISPER_MODEL_FALLBACK,
    whisperBackend: WHISPER_BACKEND_FALLBACK,
    supportedWhisperModels: [WHISPER_MODEL_FALLBACK],
    supportedWhisperBackends: [WHISPER_BACKEND_FALLBACK],
    // Per-host optional-feature report from GET /config. null when the server
    // omits it (an old build) — treated as all-available so the selector is
    // never bricked. Consumed to disable/annotate unavailable backend options
    // and to warn when the saved backend itself is unavailable.
    capabilities: null,
    // What /config last reported — the config-write baseline, so save() only
    // PUTs /config when one of these scalar config values actually changed.
    loadedProfileKey: PROFILE_FALLBACK,
    loadedShowClassification: true,
    loadedWhisperModel: WHISPER_MODEL_FALLBACK,
    loadedWhisperBackend: WHISPER_BACKEND_FALLBACK,
    configLoadFailed: false,
    overrides: {},         // {metric: {low, high}} from preferences
    display: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
    bands: {},             // {metric: {low, high}} the edited values
    baseline: null,        // serialized snapshot for dirty detection
    saving: false,
  };
  var ui = {};

  function profileByKey(key) {
    for (var i = 0; i < state.profiles.length; i++) {
      if (state.profiles[i].key === key) return state.profiles[i];
    }
    return null;
  }

  // {metric: {low, high}} the selected profile targets by default (no overrides).
  function profileDefaults(key) {
    var p = profileByKey(key);
    var out = {};
    if (p && p.target_bands) {
      Object.keys(p.target_bands).forEach(function (m) {
        var b = p.target_bands[m];
        if (b) out[m] = { low: b.low, high: b.high };
      });
    }
    return out;
  }

  // Edited bands = the override (if complete) else the profile default, for each
  // metric the profile targets.
  function initBands() {
    var defs = profileDefaults(state.profileKey);
    state.bands = {};
    Object.keys(defs).forEach(function (m) {
      state.bands[m] = L.effectiveBand(defs[m], state.overrides[m]);
    });
  }

  // A stable serialization of everything that gets persisted, for dirty checks.
  function snapshot() {
    return JSON.stringify({
      profile: state.profileKey,
      gender: state.showClassification,
      whisper_model: state.whisperModel,
      whisper_backend: state.whisperBackend,
      display: state.display,
      overrides: L.diffOverrides(profileDefaults(state.profileKey), state.bands),
    });
  }
  function isDirty() { return state.baseline !== null && snapshot() !== state.baseline; }

  function bandsValid() {
    return Object.keys(state.bands).every(function (m) {
      var b = state.bands[m];
      return L.validateBand(b.low, b.high).ok;
    });
  }

  // ── build (static skeleton; data fills in via render) ───────────────────────
  function build() {
    while (view.firstChild) view.removeChild(view.firstChild);

    ui.profileSelect = el("select", { class: "sel", attrs: { "aria-label": "Base profile" },
      on: { change: function (e) { onProfileChange(e.target.value); } } });
    ui.bandsHost = el("div", {});
    ui.gender = el("div", { class: "switch", attrs: { role: "switch", tabindex: "0", "aria-checked": "true" },
      on: { click: toggleGender, keydown: function (e) {
        if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggleGender(); }
      } } });
    ui.unitSeg = buildSeg([
      { value: "dispersion_hz", label: "Formant dispersion (Hz)" },
      { value: "vtl_cm", label: "Vocal tract length (cm)" },
    ], function (v) { state.display.resonance_unit = v; syncControls(); });
    ui.zoomSeg = buildSeg([
      { value: "phrase", label: "Phrase" },
      { value: "full", label: "Full recording" },
    ], function (v) { state.display.default_timeline_zoom = v; syncControls(); });
    ui.whisperModelSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper model" },
      on: { change: function (e) { state.whisperModel = e.target.value; syncControls(); } } });
    ui.whisperBackendSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper backend" },
      on: { change: function (e) { state.whisperBackend = e.target.value; syncControls(); } } });

    ui.status = el("p", { class: "text-xs text-fog2", text: "" });
    ui.resetBtn = el("button", { class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: "Reset to defaults",
      attrs: { type: "button" }, on: { click: resetDefaults } });
    ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Save changes",
      attrs: { type: "button" }, on: { click: save } });

    var main = el("main", { class: "va-settings max-w-[1040px] mx-auto px-6" });

    main.appendChild(el("section", { class: "reveal pt-9 pb-2", children: [
      el("a", { class: "text-xs nav-link inline-flex items-center gap-1.5 mb-4", text: "Back", attrs: { href: "#home" } }),
      el("h1", { class: "text-[1.7rem] font-700 tracking-tight", text: "Settings" }),
      el("p", { class: "text-fog mt-1.5", text:
        "Most changes apply across Analyze, Practice, and Home when you press Save below. "
        + "Gender coding applies immediately." }),
    ] }));

    // Targets
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("div", { class: "flex items-center justify-between flex-wrap gap-3 mb-2", children: [
        el("p", { class: "kicker", text: "Targets · your goal bands" }),
        el("label", { class: "flex items-center gap-2.5 text-sm", children: [
          el("span", { class: "text-fog2", text: "Base profile" }), ui.profileSelect,
        ] }),
      ] }),
      el("p", { class: "set-help mb-2", text:
        "Your edits are layered on the selected profile — they set the shaded bands on Analyze, "
        + "the ring on Practice, and the target line on Home." }),
      ui.bandsHost,
    ] }));

    // Display
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("p", { class: "kicker mb-2", text: "Display" }),
      settingRow("Gender coding",
        "Show the masculine / androgynous / feminine reference bands and position colouring. "
        + "Turn off to see raw values and your own target band only. Applies everywhere "
        + "immediately and clears any per-page gender-coding toggles.", ui.gender),
      settingRow("Resonance unit",
        "How resonance reads across the app. Both are the same measurement; dispersion in hertz is the "
        + "default, centimetres when that's more intuitive.", ui.unitSeg),
      settingRow("Default timeline zoom",
        "Where the Analyze timeline opens. Phrase keeps contours legible on long recordings.", ui.zoomSeg),
    ] }));

    // Transcription
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("p", { class: "kicker mb-2", text: "Transcription" }),
      settingRow("Whisper backend",
        "Auto chooses the fastest available backend on this machine: MLX on native Apple Silicon when installed, faster-whisper elsewhere.",
        ui.whisperBackendSelect),
      settingRow("Whisper model",
        "Small is the default quality/speed balance for word timestamps. Smaller models are faster; larger models are heavier.",
        ui.whisperModelSelect),
    ] }));

    // Remote access — the shared-secret access key for a tailscale-served
    // server. Client-local (stored per device in localStorage via vaAuthFetch),
    // so it saves on edit independently of the one-save form below.
    ui.authKeyInput = el("input", { class: "sel", attrs: {
      type: "password", autocomplete: "off", autocapitalize: "none",
      spellcheck: "false", placeholder: "Paste your access key",
      "aria-label": "Remote access key" },
      on: { change: function (e) { onAuthKeyChange(e.target.value); } } });
    ui.authStatus = el("div", { class: "set-help mt-1", text: "" });
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("p", { class: "kicker mb-2", text: "Remote access" }),
      settingRow("Access key",
        "Only needed when this server is exposed to your tailnet with a shared "
        + "secret (VOCAL_WEB_SECRET). Paste the same key here so uploads, saves, "
        + "and deletes are allowed from this device. Stored on this device only; "
        + "leave blank on a localhost server.",
        el("div", { class: "flex flex-col items-stretch gap-1 shrink-0", style: "min-width:16rem",
          children: [ui.authKeyInput, ui.authStatus] })),
    ] }));

    // Layout
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("p", { class: "kicker mb-2", text: "Layout" }),
      settingRow("Per-surface panel layout",
        "Home, Analyze, and Practice each remember their own panel order, hidden panels, and added blocks. Use Customize on a surface to rearrange panels.",
        el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text: "Reset all layouts", attrs: { type: "button" }, on: { click: resetLayouts } })),
    ] }));

    // Save bar
    main.appendChild(el("section", { class: "reveal rule pt-6 pb-16", children: [
      el("div", { class: "flex items-center justify-between flex-wrap gap-4", children: [
        ui.status,
        el("div", { class: "flex items-center gap-3", children: [ui.resetBtn, ui.saveBtn] }),
      ] }),
    ] }));

    view.appendChild(main);
    state.built = true;
  }

  function settingRow(label, help, control) {
    return el("div", { class: "set-row", children: [
      el("div", { class: "min-w-0", children: [
        el("div", { class: "set-label", text: label }),
        el("div", { class: "set-help", text: help }),
      ] }),
      control,
    ] });
  }

  function buildSeg(options, onPick) {
    var seg = el("div", { class: "seg" });
    seg._buttons = options.map(function (opt) {
      var btn = el("button", { text: opt.label, attrs: { type: "button", "data-value": opt.value },
        on: { click: function () { onPick(opt.value); } } });
      seg.appendChild(btn);
      return btn;
    });
    return seg;
  }

  function whisperOptionLabel(value) {
    if (value === "auto") return "Auto (fastest available)";
    if (value === "mlx") return "MLX (Apple Silicon)";
    if (value === "faster-whisper") return "faster-whisper";
    return value;
  }

  function populateOptions(select, values, labeler) {
    if (!select) return;
    while (select.firstChild) select.removeChild(select.firstChild);
    values.forEach(function (value) {
      select.appendChild(el("option", { text: labeler ? labeler(value) : value, attrs: { value: value } }));
    });
  }

  // Whether the currently-selected whisper backend (the saved one until the
  // user edits — unavailable options are disabled, so a select edit can only
  // move to an available one) is unavailable on this host per the capability
  // report.
  // Drives the persisted-but-unavailable warning without ever rewriting
  // state.whisperBackend (we annotate + warn, never silently switch the
  // user's saved choice).
  function savedBackendUnavailable() {
    return !L.backendAvailability(state.capabilities, state.whisperBackend).available;
  }

  // Populate the backend <select>, disabling + annotating any option the server
  // reports as not installed. Unlike populateOptions this is capability-aware,
  // so it lives apart from the plain model list. The saved value stays selected
  // even when disabled — the guard is to surface, not overwrite, an
  // now-unavailable saved backend.
  function populateBackendOptions() {
    var select = ui.whisperBackendSelect;
    if (!select) return;
    while (select.firstChild) select.removeChild(select.firstChild);
    state.supportedWhisperBackends.forEach(function (value) {
      var avail = L.backendAvailability(state.capabilities, value);
      var label = whisperOptionLabel(value);
      // Options can only hold text, so the annotation is appended to the
      // label text via textContent (never innerHTML).
      var text = avail.available ? label : label + " — " + avail.annotation;
      var opt = el("option", { text: text, attrs: { value: value } });
      if (!avail.available) opt.disabled = true;
      // Keep the saved backend visibly selected even if it is disabled, so the
      // guard never silently drops the user's persisted choice.
      if (value === state.whisperBackend) opt.selected = true;
      select.appendChild(opt);
    });
  }

  // ── render the editable band rows for the current profile ───────────────────
  function renderBands() {
    var host = ui.bandsHost;
    while (host.firstChild) host.removeChild(host.firstChild);
    var defs = profileDefaults(state.profileKey);
    var keys = Object.keys(state.bands);
    if (!keys.length) {
      host.appendChild(el("p", { class: "set-help", style: "border-top:1px solid var(--line);padding-top:1.2rem",
        text: "This profile tracks your measurements without a target band. Pick a reference profile to set goals." }));
      return;
    }
    METRICS.forEach(function (metric) {
      if (!state.bands[metric.key]) return;
      host.appendChild(bandRow(metric, defs[metric.key]));
    });
  }

  function bandRow(metric, defaultBand) {
    var band = state.bands[metric.key];
    var lowInput = el("input", { class: "num", attrs: {
      value: fmt(band.low), inputmode: "decimal", "aria-label": metric.label + " low" },
      on: { change: function (e) { onBandEdit(metric.key, "low", e.target.value); } } });
    var highInput = el("input", { class: "num", attrs: {
      value: fmt(band.high), inputmode: "decimal", "aria-label": metric.label + " high" },
      on: { change: function (e) { onBandEdit(metric.key, "high", e.target.value); } } });

    var help = el("div", { class: "set-help", text: metric.help });
    if (metric.vtl) {
      var lo = L.vtlCm(band.high), hi = L.vtlCm(band.low); // higher Hz -> shorter tract
      if (lo != null && hi != null) {
        help.appendChild(el("span", { class: "block mono text-fog2 mt-1",
          text: "≈ " + lo + "–" + hi + " cm vocal tract" }));
      }
    }

    var valid = L.validateBand(band.low, band.high);
    var unit = (L.DOMAINS[metric.key] && L.DOMAINS[metric.key].unit) || "Hz";
    var controls = [
      lowInput, el("span", { class: "to", text: "–" }), highInput,
      el("span", { class: "to", text: unit }),
    ];
    if (defaultBand && !L.bandsEqual(defaultBand, band)) {
      controls.push(el("a", { class: "reset-link ml-1", text: "reset",
        attrs: { href: "#settings", title: "Reset to profile default", role: "button" },
        on: { click: function (e) { e.preventDefault(); resetRow(metric.key); } } }));
    }

    return el("div", { class: "set-row", children: [
      el("div", { class: "min-w-0", children: [
        el("div", { class: "set-label", text: metric.label }),
        help,
        valid.ok ? null : el("div", { class: "text-xs mt-1", style: "color:var(--rust)", text: valid.error }),
      ] }),
      el("div", { class: "flex items-center gap-2.5 shrink-0", children: controls }),
    ] });
  }

  // Hz bands are whole numbers; the ST band keeps one decimal (3.5 ST must
  // not render — or clamp-report — as 4).
  function fmt(value) {
    if (!Number.isFinite(value)) return "";
    return String(Math.round(value * 10) / 10);
  }

  // ── interactions ────────────────────────────────────────────────────────────
  function onProfileChange(key) {
    state.profileKey = key;
    initBands();
    renderBands();
    syncControls();
  }

  function onBandEdit(metricKey, edge, raw) {
    var band = state.bands[metricKey];
    if (!band) return;
    var num = parseFloat(raw);
    var next = { low: band.low, high: band.high };
    next[edge] = num;
    var clamped = L.clampBand(metricKey, next.low, next.high);
    state.bands[metricKey] = clamped;
    renderBands();
    // A finite entry outside the sanity domain is silently rewritten by the
    // clamp — tell the user instead of letting their value change unexplained.
    if (Number.isFinite(num) && clamped[edge] !== num) {
      var unit = (L.DOMAINS[metricKey] && L.DOMAINS[metricKey].unit) || "Hz";
      setStatus("Outside the supported range — capped to " + fmt(clamped[edge]) + " " + unit + ".");
      syncSaveButton();
    } else {
      syncControls();
    }
  }

  function resetRow(metricKey) {
    var defs = profileDefaults(state.profileKey);
    if (defs[metricKey]) state.bands[metricKey] = { low: defs[metricKey].low, high: defs[metricKey].high };
    renderBands();
    syncControls();
  }

  // The gender switch persists on click (a role="switch" that only applied on
  // a distant Save read as an instant toggle — flip-and-navigate silently
  // discarded the change). Optimistic: flip + rebaseline now, revert if the
  // write fails. Other pending edits keep the one-save model. Persisting goes
  // through vaGenderPrefs.setGlobal, which also resets every page-level
  // gender-coding exception — the global switch must visibly apply everywhere.
  function toggleGender() {
    if (state.saving) return;
    var next = !state.showClassification;
    state.showClassification = next;
    if (state.configLoadFailed) { syncControls(); return; } // Save is gated off; stay local
    var prevLoaded = state.loadedShowClassification;
    state.loadedShowClassification = next;
    rebaselineGender(next);
    syncControls();
    var G = window.vaGenderPrefs;
    var write = G && G.setGlobal
      ? G.setGlobal(next)
      : fetch(api.getConfig(), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ show_classification: next }),
        }).then(function (r) {
          if (!r.ok) throw new Error("gender coding save failed (" + r.status + ")");
        });
    write.then(function () {
      var message = "Gender coding " + (next ? "on" : "off") + " everywhere — saved.";
      if (isDirty()) message += " Other changes still need Save.";
      setStatus(message);
    }).catch(function (err) {
      console.warn("Gender coding save failed", err);
      // Reconcile with the server rather than blindly reverting: a Save
      // racing this toggle re-sends show_classification in its own config
      // PUT, so the pre-toggle value may no longer be what's on disk.
      fetch(api.getConfig())
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; })
        .then(function (cfg) {
          var saved = cfg ? cfg.show_classification !== false : prevLoaded;
          state.showClassification = saved;
          state.loadedShowClassification = saved;
          rebaselineGender(saved);
          syncControls();
          setStatus("Couldn't save gender coding — the switch shows the saved value.");
        });
    });
  }

  // Surgical baseline update for the self-persisting switch: move only the
  // saved gender value so flipping it never blesses (or dirties) the other
  // pending form edits.
  function rebaselineGender(value) {
    if (state.baseline === null) return;
    try {
      var base = JSON.parse(state.baseline);
      base.gender = value;
      state.baseline = JSON.stringify(base);
    } catch (_err) { /* unparseable baseline — leave it alone */ }
  }

  function resetDefaults() {
    state.profileKey = state.defaultProfile;
    state.showClassification = true;
    state.whisperModel = WHISPER_MODEL_FALLBACK;
    state.whisperBackend = WHISPER_BACKEND_FALLBACK;
    state.display = { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" };
    state.overrides = {};
    initBands();
    renderBands();
    syncControls();
  }

  // ── remote access key (client-local, self-persisting) ───────────────────────
  var authApi = window.vaAuthFetch;

  function onAuthKeyChange(value) {
    if (!authApi) return;
    authApi.setKey(window, value);
    if (!(value && value.trim())) {
      setAuthStatus("Cleared on this device.");
      return;
    }
    // Verify, don't just store: an unconditional "Saved." leaves a wrong key
    // falsely green with no surface anywhere saying so. POST /auth/check is a
    // server-side no-op that the write guard covers like any real write — the
    // fetch wrapper attaches the just-stored key, so a 200 proves this key
    // works and a 401/403 proves it doesn't. On a server with no guard it
    // returns 200 for anything, which reads as "writes accepted" — still true.
    setAuthStatus("Checking the key…");
    fetch(api.authCheck(), { method: "POST" })
      .then(function (r) {
        if (r.ok) setAuthStatus("Key accepted — saved on this device.");
        else if (r.status === 401 || r.status === 403) {
          setAuthStatus("This server refused that key — check it and paste it again.");
        } else {
          setAuthStatus("Saved on this device — couldn't verify it (HTTP " + r.status + ").");
        }
      })
      .catch(function () {
        setAuthStatus("Saved on this device — couldn't reach the server to verify it.");
      });
  }

  function setAuthStatus(msg) {
    if (ui.authStatus) ui.authStatus.textContent = msg;
  }

  // Reflect the stored key and whether the server requires one. Failure to read
  // /auth (offline, old server) is non-fatal — the field still works.
  function loadAuthStatus() {
    if (!authApi || !ui.authKeyInput) return;
    ui.authKeyInput.value = authApi.getKey(window) || "";
    fetch(api.authStatus())
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (data) {
        if (data && data.required) {
          setAuthStatus(authApi.getKey(window)
            ? "This server requires a key — set on this device."
            : "This server requires a key — paste it to enable saving.");
        } else if (data) {
          setAuthStatus("This server doesn't require a key.");
        }
      });
  }

  function resetLayouts() {
    prefs.patch({ layout: { home: [], studio: [], practice: [] } }).then(function () {
      setStatus("Layouts reset.");
    }).catch(function (err) {
      console.warn("Layout reset failed", err);
      setStatus("Couldn't reset layouts — try again.");
    });
  }

  // ── sync controls + save affordance to state ────────────────────────────────
  // Disable Save while saving, when the saved profile failed to load (so a
  // fallback can't overwrite it), or when the form is unchanged/invalid.
  function syncSaveButton() {
    ui.saveBtn.disabled =
      state.saving || state.configLoadFailed || !isDirty() || !bandsValid();
  }

  function syncControls() {
    // profile select
    if (ui.profileSelect.value !== state.profileKey) ui.profileSelect.value = state.profileKey;
    // gender switch
    ui.gender.classList.toggle("on", state.showClassification);
    ui.gender.setAttribute("aria-checked", state.showClassification ? "true" : "false");
    // segmented controls
    syncSeg(ui.unitSeg, state.display.resonance_unit);
    syncSeg(ui.zoomSeg, state.display.default_timeline_zoom);
    if (ui.whisperModelSelect.value !== state.whisperModel) ui.whisperModelSelect.value = state.whisperModel;
    if (ui.whisperBackendSelect.value !== state.whisperBackend) ui.whisperBackendSelect.value = state.whisperBackend;
    syncSaveButton();
    // status — skipped while a save is mid-flight or a save() set its own message.
    if (state.saving) return;
    // One save model: edits apply on Save, so the idle copy must not imply
    // auto-save ("All changes saved." next to a disabled Save button read as
    // two competing save models — UX review U6).
    if (state.configLoadFailed) setStatus("Couldn't load your saved profile — reload to edit.");
    else if (!bandsValid()) setStatus("Fix the highlighted band to save.");
    else if (isDirty()) setStatus("Unsaved changes — press Save to apply.");
    else if (savedBackendUnavailable())
      // When even "auto" is unavailable — which (per the fail-open rule in
      // backendAvailability) means every known backend is explicitly reported
      // missing — nothing on this machine can transcribe, so "install it or
      // pick another" (with every option disabled) would mislead regardless of
      // which backend is saved. Say what's actually wrong instead.
      setStatus(!L.backendAvailability(state.capabilities, "auto").available
        ? "No Whisper backend is installed on this machine — transcription is unavailable."
        : "Your saved Whisper backend (" + whisperOptionLabel(state.whisperBackend)
          + ") isn't installed on this machine — install it or pick another.");
    else setStatus("No unsaved changes.");
  }

  function syncSeg(seg, value) {
    seg._buttons.forEach(function (btn) {
      btn.classList.toggle("on", btn.getAttribute("data-value") === value);
    });
  }

  function setStatus(msg) { ui.status.textContent = msg; }

  // ── persist ─────────────────────────────────────────────────────────────────
  function save() {
    if (state.saving || state.configLoadFailed || !isDirty() || !bandsValid()) return;
    state.saving = true;
    setStatus("Saving…");
    ui.saveBtn.disabled = true;
    var overridesPatch = L.diffOverrides(profileDefaults(state.profileKey), state.bands);
    var configChanged = state.profileKey !== state.loadedProfileKey
      || state.showClassification !== state.loadedShowClassification
      || state.whisperModel !== state.loadedWhisperModel
      || state.whisperBackend !== state.loadedWhisperBackend;
    // Persist the validation-prone preferences first (target_overrides can
    // 422), but ALWAYS continue to the config PUT: config.toml and
    // preferences.json are independent stores, and a rejected PATCH must not
    // silently block the profile / gender / whisper write. Each half updates
    // its own saved-state bookkeeping, so a retry only re-sends what failed.
    var prefsSaved = false;
    var prefsError = null;
    prefs.patch({ target_overrides: overridesPatch, display: state.display }).then(function (server) {
      prefsSaved = true;
      state.overrides = (server && server.target_overrides) || {};
    }, function (err) {
      // prefs.patch here is pessimistic (no optimisticNext), so a rejected
      // PATCH leaves the cache untouched. Record and move on to config.
      prefsError = err;
    }).then(function () {
      if (!configChanged) return null;
      return fetch(api.getConfig(), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          goal_profile: state.profileKey,
          show_classification: state.showClassification,
          whisper_model: state.whisperModel,
          whisper_backend: state.whisperBackend,
        }),
      }).then(function (r) {
        if (!r.ok) {
          // Carry the status so the catch can attribute an auth refusal to
          // the access key (its field is on this very page).
          var e = new Error("config save failed (" + r.status + ")");
          e.status = r.status;
          throw e;
        }
        return r.json();
      });
    }).then(function (cfg) {
      if (cfg) {
        state.whisperModel = cfg.whisper_model || state.whisperModel;
        state.whisperBackend = cfg.whisper_backend || state.whisperBackend;
        // Drop the deduper's ttl'd /config entry so boot-style readers
        // (analyzer defaults form, gender-prefs) see the saved values.
        if (window.vaDedupFetch) window.vaDedupFetch.invalidate(api.getConfig());
      }
      state.loadedProfileKey = state.profileKey;
      state.loadedShowClassification = state.showClassification;
      state.loadedWhisperModel = state.whisperModel;
      state.loadedWhisperBackend = state.whisperBackend;
      state.saving = false;
      if (prefsError) {
        // Config landed; the baseline stays put so the form remains dirty and
        // a retry re-sends only the preferences half (configChanged is false
        // now that loaded* moved). An auth refusal points at the key field on
        // this page instead of suggesting a retry that will fail identically.
        console.warn("Settings save failed (preferences)", prefsError);
        var prefsAuthMsg = authApi
          ? authApi.authErrorMessage(prefsError && prefsError.status)
          : null;
        setStatus(prefsAuthMsg
          || "Saved your profile and transcription, but not your targets/display — try Save again.");
        syncSaveButton();
        return;
      }
      state.baseline = snapshot();
      syncControls(); // not dirty now → "All changes saved."
    }).catch(function (err) {
      console.warn("Settings save failed", err);
      state.saving = false;
      var authMsg = authApi ? authApi.authErrorMessage(err && err.status) : null;
      setStatus(authMsg
        || (prefsSaved
          ? "Saved your targets, but the profile/gender didn't — try Save again."
          : "Couldn't save — try again."));
      syncSaveButton();
    });
  }

  // ── load + activation ───────────────────────────────────────────────────────
  function populateProfileOptions() {
    var sel = ui.profileSelect;
    while (sel.firstChild) sel.removeChild(sel.firstChild);
    state.profiles.forEach(function (p) {
      sel.appendChild(el("option", { text: p.display_name, attrs: { value: p.key } }));
    });
  }

  function load() {
    var prefsState = prefs.get();
    return Promise.all([
      fetch(api.getConfig()).then(function (r) { return r.ok ? r.json() : null; }),
      fetch(api.listProfiles()).then(function (r) { return r.ok ? r.json() : null; }),
      prefsState ? Promise.resolve(prefsState) : prefs.load(),
    ]).then(function (res) {
      var cfg = res[0], prof = res[1], pr = res[2];
      if (cfg) {
        state.profileKey = cfg.goal_profile || PROFILE_FALLBACK;
        state.showClassification = cfg.show_classification !== false;
        state.supportedWhisperModels = Array.isArray(cfg.supported_models) && cfg.supported_models.length
          ? cfg.supported_models
          : [WHISPER_MODEL_FALLBACK];
        state.supportedWhisperBackends = Array.isArray(cfg.supported_backends) && cfg.supported_backends.length
          ? cfg.supported_backends
          : [WHISPER_BACKEND_FALLBACK];
        state.whisperModel = cfg.whisper_model || state.supportedWhisperModels[0] || WHISPER_MODEL_FALLBACK;
        state.whisperBackend = cfg.whisper_backend || WHISPER_BACKEND_FALLBACK;
        // A server that predates the capabilities field leaves this null, which
        // backendAvailability reads as all-available (never brick the selector).
        // A PRESENT-but-malformed report gets the same all-available treatment,
        // but unlike the old-server case it is a server schema regression —
        // leave a breadcrumb instead of letting the gating no-op untraceably.
        if (L.capabilitiesMalformed(cfg.capabilities)) {
          console.warn("Settings: /config capabilities is malformed; treating every backend as available.");
        }
        state.capabilities = cfg.capabilities || null;
        state.configLoadFailed = false;
      } else {
        // Don't render the fallback profile as if it were saved — that would let
        // a Save overwrite real config with defaults. Flag it; syncControls gates
        // Save off and shows a reload prompt.
        state.configLoadFailed = true;
        console.warn("Settings: /config did not load; showing fallback, not your saved profile.");
      }
      populateOptions(ui.whisperModelSelect, state.supportedWhisperModels);
      populateBackendOptions();
      if (prof) {
        state.profiles = prof.profiles || [];
        state.defaultProfile = prof.default_profile || PROFILE_FALLBACK;
      }
      if (pr) {
        state.overrides = pr.target_overrides || {};
        if (pr.display) {
          state.display = {
            resonance_unit: pr.display.resonance_unit || "dispersion_hz",
            default_timeline_zoom: pr.display.default_timeline_zoom || "phrase",
          };
        }
      }
      state.loadedProfileKey = state.profileKey;
      state.loadedShowClassification = state.showClassification;
      state.loadedWhisperModel = state.whisperModel;
      state.loadedWhisperBackend = state.whisperBackend;
      populateProfileOptions();
      initBands();
      state.baseline = snapshot();
      renderBands();
      syncControls();
      loadAuthStatus();
    }).catch(function (err) {
      // Leaving the pre-load state with a null baseline silently bricked the
      // form: Save stayed disabled (nothing is "dirty" against no baseline)
      // while the status claimed "No unsaved changes". Flag the failure so
      // syncControls shows the reload prompt; the next activate() retries.
      console.warn("Settings load failed", err);
      state.configLoadFailed = true;
      if (state.built) syncControls();
    });
  }

  function activate() {
    if (!state.built) build();
    load();
  }
  function isActive() { return (window.location.hash || "").replace(/^#/, "") === "settings"; }
  window.addEventListener("hashchange", function () { if (isActive()) activate(); });
  if (isActive()) activate();

  window.VocalAnalyzerSettings = { activate: activate };
})();
