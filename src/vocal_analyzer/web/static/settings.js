/*
 * Settings surface — everything that drives the other surfaces lives here.
 *
 * Renders into #settings-view:
 *   - Targets: a base-profile select (goal_profile) + editable target bands
 *     written as target_overrides on the chosen profile (decision #9). Only the
 *     metrics the effective profile actually composes are editable (pitch +
 *     formant dispersion); a tracking-only profile targets nothing.
 *   - Display: gender coding (show_classification), resonance unit, default zoom.
 *
 * goal_profile + show_classification live in config.toml (PUT /config); the
 * target_overrides + display prefs live in preferences.json (PATCH /preferences
 * via the prefs store). The branchy math (validation, clamp, diff) lives in
 * settings-logic.js. DOM is built with createElement/textContent (security hook).
 */
(function () {
  "use strict";

  var L = window.vaSettingsLogic;
  var api = window.apiClient;
  var prefs = window.vaPrefs;
  var view = document.getElementById("settings-view");
  if (!L || !api || !prefs || !view) return;

  var PROFILE_FALLBACK = "feminine_reference";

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
    ], function (v) { state.display.resonance_unit = v; renderBands(); syncControls(); });
    ui.zoomSeg = buildSeg([
      { value: "phrase", label: "Phrase" },
      { value: "full", label: "Full recording" },
    ], function (v) { state.display.default_timeline_zoom = v; syncControls(); });

    ui.status = el("p", { class: "text-xs text-fog2", text: "" });
    ui.resetBtn = el("button", { class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: "Reset to defaults",
      attrs: { type: "button" }, on: { click: resetDefaults } });
    ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Save changes",
      attrs: { type: "button" }, on: { click: save } });

    var main = el("main", { class: "va-settings max-w-[1040px] mx-auto px-6" });

    main.appendChild(el("section", { class: "reveal pt-9 pb-2", children: [
      el("h1", { class: "text-[1.7rem] font-700 tracking-tight", text: "Settings" }),
      el("p", { class: "text-fog mt-1.5", text:
        "Saved to your config and preferences — they drive every surface: Analyze, Practice, and Home stay in sync." }),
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
        "Edits below are saved as target_overrides on the selected profile — they set the shaded bands "
        + "on Analyze, the ring on Practice, and the target line on Home." }),
      ui.bandsHost,
    ] }));

    // Display
    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
      el("p", { class: "kicker mb-2", text: "Display" }),
      settingRow("Gender coding",
        "Show the masculine / androgynous / feminine reference bands and position colouring. "
        + "Turn off to see raw values and your own target band only. On by default.", ui.gender),
      settingRow("Resonance unit",
        "How resonance reads across the app. Both are the same measurement; dispersion in hertz is the "
        + "default, centimetres when that's more intuitive.", ui.unitSeg),
      settingRow("Default timeline zoom",
        "Where the Analyze timeline opens. Phrase keeps contours legible on long recordings.", ui.zoomSeg),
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
      value: fmt(band.low), inputmode: "numeric", "aria-label": metric.label + " low" },
      on: { change: function (e) { onBandEdit(metric.key, "low", e.target.value); } } });
    var highInput = el("input", { class: "num", attrs: {
      value: fmt(band.high), inputmode: "numeric", "aria-label": metric.label + " high" },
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
    var controls = [
      lowInput, el("span", { class: "to", text: "–" }), highInput,
      el("span", { class: "to", text: "Hz" }),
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

  function fmt(value) {
    return Number.isFinite(value) ? String(Math.round(value)) : "";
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
    syncControls();
  }

  function resetRow(metricKey) {
    var defs = profileDefaults(state.profileKey);
    if (defs[metricKey]) state.bands[metricKey] = { low: defs[metricKey].low, high: defs[metricKey].high };
    renderBands();
    syncControls();
  }

  function toggleGender() {
    state.showClassification = !state.showClassification;
    syncControls();
  }

  function resetDefaults() {
    state.profileKey = state.defaultProfile;
    state.showClassification = true;
    state.display = { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" };
    state.overrides = {};
    initBands();
    renderBands();
    syncControls();
  }

  // ── sync controls + save affordance to state ────────────────────────────────
  function syncControls() {
    // profile select
    if (ui.profileSelect.value !== state.profileKey) ui.profileSelect.value = state.profileKey;
    // gender switch
    ui.gender.classList.toggle("on", state.showClassification);
    ui.gender.setAttribute("aria-checked", state.showClassification ? "true" : "false");
    // segmented controls
    syncSeg(ui.unitSeg, state.display.resonance_unit);
    syncSeg(ui.zoomSeg, state.display.default_timeline_zoom);
    // save affordance
    var dirty = isDirty();
    var valid = bandsValid();
    ui.saveBtn.disabled = state.saving || !dirty || !valid;
    if (!state.saving) {
      if (!valid) setStatus("Fix the highlighted band to save.");
      else if (dirty) setStatus("Unsaved changes.");
      else setStatus("All changes saved.");
    }
  }

  function syncSeg(seg, value) {
    seg._buttons.forEach(function (btn) {
      btn.classList.toggle("on", btn.getAttribute("data-value") === value);
    });
  }

  function setStatus(msg) { ui.status.textContent = msg; }

  // ── persist ─────────────────────────────────────────────────────────────────
  function save() {
    if (state.saving || !isDirty() || !bandsValid()) return;
    state.saving = true;
    setStatus("Saving…");
    ui.saveBtn.disabled = true;
    var overridesPatch = L.diffOverrides(profileDefaults(state.profileKey), state.bands);
    var configBody = { goal_profile: state.profileKey, show_classification: state.showClassification };
    fetch(api.getConfig(), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(configBody),
    }).then(function (r) {
      if (!r.ok) throw new Error("config save failed");
      return prefs.patch({ target_overrides: overridesPatch, display: state.display });
    }).then(function (server) {
      state.overrides = (server && server.target_overrides) || {};
      state.saving = false;
      state.baseline = snapshot();
      setStatus("Saved.");
      syncControls();
    }).catch(function (err) {
      console.warn("Settings save failed", err);
      state.saving = false;
      setStatus("Couldn't save — try again.");
      syncControls();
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
      }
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
      populateProfileOptions();
      initBands();
      state.baseline = snapshot();
      renderBands();
      syncControls();
    }).catch(function (err) { console.warn("Settings load failed", err); });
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
