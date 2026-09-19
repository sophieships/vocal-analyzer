/*
 * Home / Progress surface.
 *
 * Renders the recordings library, a progress-over-time chart, a standing strip
 * of channel meters, multi-file upload + background queue, and suggested focus.
 * Driven by the descriptor/block registry (descriptors.js) so layout editing
 * (Customize mode) is additive later: each block is a registered render fn and
 * the surface renders an ordered DEFAULT layout. Data comes from the enriched
 * GET /sessions (headline metrics + target bands). DOM is built with
 * createElement/textContent (no raw-HTML setters — per the security hook).
 */
(function () {
  "use strict";

  var D = window.vaDescriptors;
  var api = window.apiClient;
  var M = window.vaHomeMath;
  var HL = window.vaHomeLogic;
  var F = window.vaRecFormat;
  var view = document.getElementById("home-view");
  if (!D || !api || !M || !HL || !F || !view) return;

  // ── DOM helpers ───────────────────────────────────────────────────────────
  // Canonical element builder, shared across surfaces (dom-helpers.js). Aliased
  // so the call sites below stay untouched.
  var el = window.vaDom.el;

  function svgEl(tag, attrs) {
    var node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach(function (k) {
      node.setAttribute(k, attrs[k]);
    });
    return node;
  }

  // Small stroke icons for actions (prototype): built with createElementNS,
  // never raw-HTML strings. currentColor follows the button's text colour.
  var ICON_PATHS = {
    upload: "M12 16V4m0 0L7 9m5-5l5 5M5 20h14",
    mic: "M12 18.5A6.5 6.5 0 0018.5 12M12 18.5A6.5 6.5 0 015.5 12M12 18.5V22M9 22h6"
      + "M12 2.5a3 3 0 013 3v6a3 3 0 11-6 0v-6a3 3 0 013-3z",
    chevron: "M6 9l6 6 6-6",
    play: "M8 5l11 7-11 7V5z",
  };
  function actionIcon(name, size) {
    var svg = svgEl("svg", {
      width: String(size || 16),
      height: String(size || 16),
      viewBox: "0 0 24 24",
      fill: "none",
      "aria-hidden": "true",
    });
    svg.appendChild(svgEl("path", {
      d: ICON_PATHS[name],
      stroke: "currentColor",
      "stroke-width": "1.7",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
    }));
    return svg;
  }

  function fmt(value, digits) {
    if (value == null || isNaN(value)) return "—";
    return Number(value).toFixed(digits == null ? 0 : digits);
  }

  // Recording-card language (mm:ss, "Jun 7", "Live session", "median N Hz")
  // comes from the shared vaRecFormat module so Home and the Studio rail can
  // never disagree about the same session.
  function clock(seconds) {
    return F.clock(seconds) || "—";
  }

  function todayLabel() {
    try {
      return new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    } catch (_err) {
      return "Today";
    }
  }

  function firstFinite(values) {
    for (var i = 0; i < values.length; i++) {
      if (values[i] != null && !isNaN(values[i])) return Number(values[i]);
    }
    return null;
  }

  function deltaFor(field, sessions) {
    var latest = sessions[0] && sessions[0].headlines ? sessions[0].headlines[field] : null;
    var prior = firstFinite(sessions.slice(1).map(function (s) { return s.headlines && s.headlines[field]; }));
    if (latest == null || prior == null || isNaN(latest) || isNaN(prior)) return null;
    return Number(latest) - prior;
  }

  // Colour by goal direction, not arrow shape: toward the target band = mint,
  // away from it = rust, no band / no real change = neutral (UX review U1).
  function deltaBadge(delta, unit, digits, latest, band) {
    if (delta == null || isNaN(delta) || Math.abs(delta) < 0.05) {
      return el("span", { class: "text-xs font-700 text-fog2", text: "steady" });
    }
    var dir = M.deltaDirection(delta, latest, band);
    var cls = dir === "good" ? "delta-up" : dir === "bad" ? "delta-down" : "text-fog2";
    var title = dir === "good"
      ? "Moving toward your target band since the previous take"
      : dir === "bad"
        ? "Moving away from your target band since the previous take"
        : "Change since the previous take";
    var up = delta > 0;
    return el("span", {
      class: "text-xs font-700 " + cls,
      attrs: { title: title },
      text: (up ? "▲ " : "▼ ") + fmt(Math.abs(delta), digits) + " " + unit,
    });
  }

  // Always name the reference: "39 below" left newcomers asking "below
  // what?" — and reading it as a verdict rather than a distance (review U10).
  function targetDistance(value, band, unit, digits) {
    if (value == null || !band) return "Target " + fmt(band && band[0], digits) + "–" + fmt(band && band[1], digits) + " " + unit;
    if (value < band[0]) return fmt(band[0] - value, digits) + " " + unit + " below target";
    if (value > band[1]) return fmt(value - band[1], digits) + " " + unit + " above target";
    return "in target";
  }

  // ── segmented LED meter (value within a target band) ──────────────────────
  function ledMeter(min, max, value, bandLo, bandHi, segs) {
    segs = segs || 24;
    var meter = el("div", { class: "led mt-3" });
    var filled = Math.round(M.ledFraction(value, min, max) * segs);
    for (var i = 0; i < segs; i++) {
      var segVal = min + ((i + 0.5) / segs) * (max - min);
      var inBand = bandLo != null && bandHi != null && segVal >= bandLo && segVal <= bandHi;
      var seg = el("span", { class: "seg" + (inBand ? " band" : "") + (i < filled ? " on" : "") });
      seg.style.transitionDelay = i * 16 + "ms";
      meter.appendChild(seg);
    }
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        meter.classList.add("go");
      });
    });
    return meter;
  }

  // ── the standing-strip / progress channels (canonical default per family) ──
  // Keys + labels come from the shared headline list (descriptors.js) —
  // the same set Studio's key numbers and the server's headlines use; only
  // the per-channel display extras (units, scales, digits) live here.
  var CHANNEL_DISPLAY = {
    f0: { unit: "Hz", target: "pitch", min: 90, max: 260, digits: 0 },
    formant_dispersion: { unit: "Hz", target: "resonance", min: 950, max: 1350, digits: 0 },
    pitch_expressiveness: {
      unit: "ST",
      target: "expressiveness",
      band: [3, 6], // legacy fallback for payloads without the served band
      min: 0,
      max: 8,
      digits: 1,
    },
  };
  var CHANNELS = D.HEADLINE_METRICS.map(function (m) {
    var channel = { key: m.key, label: m.label };
    var extra = CHANNEL_DISPLAY[m.key] || {};
    Object.keys(extra).forEach(function (k) { channel[k] = extra[k]; });
    return channel;
  });
  var SIMILARITY_CHANNEL = {
    key: "speaker_similarity",
    label: "Voice similarity",
    unit: "",
    digits: 2,
  };

  // The server-resolved band (overrides applied) wins; a channel's static
  // band is only the fallback for payloads that predate it being served.
  function channelBand(channel, targets) {
    if (!channel.target || !targets
        || !Object.prototype.hasOwnProperty.call(targets, channel.target)) {
      return channel.band || null;
    }
    var configured = targets[channel.target];
    return configured && configured.low != null && configured.high != null
      ? [configured.low, configured.high]
      : null;
  }

  function channelByKey(key) {
    if (key === SIMILARITY_CHANNEL.key) return SIMILARITY_CHANNEL;
    return CHANNELS.filter(function (c) { return c.key === key; })[0] || null;
  }

  // The resonance channel's numbers in the chosen display unit. dispersion Hz
  // passes through unchanged (every other channel always does); vtl_cm is a
  // monotonic-decreasing transform (17500/hz) so the value, target band, and
  // per-session delta convert together — the band's endpoints SWAP under the
  // inversion (shared vaSettingsLogic.resonanceBand). Returns display-space
  // {value, unit, digits, band, delta}; the LED meter keeps the raw Hz scale
  // (it's positional, with no numerals, so "feminine = further right" reads the
  // same as the pitch channel).
  function channelDisplay(channel, value, band, deltaHz) {
    var SL = window.vaSettingsLogic;
    if (channel.key !== "formant_dispersion" || state.resonanceUnit !== "vtl_cm" || !SL) {
      return { value: value, unit: channel.unit, digits: channel.digits, band: band, delta: deltaHz };
    }
    var r = SL.resonanceReading(value, "vtl_cm");
    var b = band ? SL.resonanceBand({ low: band[0], high: band[1] }, "vtl_cm") : null;
    var delta = null;
    if (deltaHz != null && value != null && r.value != null) {
      var prior = SL.resonanceReading(value - deltaHz, "vtl_cm").value;
      if (prior != null) delta = r.value - prior;
    }
    return {
      value: r.value,
      unit: r.unit,
      digits: r.digits,
      band: b ? [b.low, b.high] : null,
      delta: delta,
    };
  }

  // One value tile: label, big number + unit, the LED band meter, and the target.
  // Shared by the standing strip (3 cells) and a standalone metric_channel block.
  function channelCell(channel, ctx) {
    var latest = ctx.state.sessions[0];
    var rawValue = latest && latest.headlines ? latest.headlines[channel.key] : null;
    var rawBand = channelBand(channel, ctx.state.targets);
    // The meter scale expands on BOTH sides: an edited band (or a reading)
    // outside the channel's display span must stay visible, not clip against
    // either edge (the target editor's clamp domain is wider than the span).
    var meterMax = Math.max(
      channel.max,
      rawValue == null ? channel.max : rawValue,
      rawBand ? rawBand[1] : channel.max
    );
    var meterMin = Math.min(
      channel.min,
      rawValue == null ? channel.min : rawValue,
      rawBand ? rawBand[0] : channel.min
    );
    var d = channelDisplay(channel, rawValue, rawBand, deltaFor(channel.key, ctx.state.sessions));
    var dist = targetDistance(d.value, d.band, d.unit, d.digits);
    var children = [
      el("div", {
        class: "flex items-center justify-between",
        children: [
          el("span", { class: "text-fog2 text-xs font-600 tracking-wide uppercase", text: channel.label }),
          deltaBadge(d.delta, d.unit, d.digits, d.value, d.band),
        ],
      }),
      el("div", {
        class: "mt-2 flex items-baseline gap-2",
        children: [
          el("span", { class: "mono text-[1.9rem] font-600", text: fmt(d.value, d.digits) }),
          el("span", { class: "text-sm text-fog2", text: d.unit }),
        ],
      }),
      // Meter stays on the raw Hz scale (positional; no numerals shown).
      ledMeter(meterMin, meterMax, rawValue, rawBand ? rawBand[0] : null, rawBand ? rawBand[1] : null),
    ];
    if (d.band) {
      children.push(
        el("p", {
          class: "mt-2.5 text-xs text-fog2",
          children: [
            document.createTextNode("Target "),
            el("span", { class: "mono text-fog", text: fmt(d.band[0], d.digits) + "–" + fmt(d.band[1], d.digits) + " " + d.unit }),
            document.createTextNode(" · "),
            el("span", { class: dist === "in target" ? "delta-up" : "text-amber", text: dist }),
          ],
        })
      );
    }
    return el("div", { children: children });
  }

  // ── block render functions ────────────────────────────────────────────────

  // "over 2 weeks" / "over 9 days" / "recently" for the practice-trend clause.
  // Spans under two days read "recently" (no "over 1 days"); weeks only from a
  // true fortnight so a 12-day span isn't overstated as "2 weeks".
  function trendSpanLabel(days) {
    if (!days || days < 2) return "recently";
    if (days < 14) return "over " + days + " days";
    return "over " + Math.round(days / 7) + " weeks";
  }

  // Hero subline with the prototype's emphasis: mono numbers, the relation
  // phrase amber when off band / mint when inside it. Plain sentence (no
  // colour) when there is no take or no band to relate to.
  function heroSubline(ctx) {
    var p = el("p", { class: "mt-2 text-[1.02rem] text-fog" });
    var latest = ctx.state.sessions[0];
    var f0 = latest && latest.headlines ? latest.headlines.f0 : null;
    var band = channelBand(CHANNELS[0], ctx.state.targets);
    if (f0 == null) {
      p.textContent = "Upload a recording or start practice to begin tracking your voice.";
    } else {
      p.appendChild(document.createTextNode("Your latest take came in at "));
      p.appendChild(el("span", { class: "mono", style: "color:var(--chalk)", text: fmt(f0, 0) + " Hz" }));
      var rel = M.bandRelation(f0, band);
      if (!rel) {
        p.appendChild(document.createTextNode("."));
      } else if (rel.state === "in") {
        p.appendChild(document.createTextNode(" — "));
        p.appendChild(el("span", { class: "delta-up font-600", text: "inside your target band" }));
        p.appendChild(document.createTextNode("."));
      } else {
        p.appendChild(document.createTextNode(" — "));
        p.appendChild(el("span", { class: "mono", style: "color:var(--chalk)", text: fmt(rel.delta, 0) + " Hz" }));
        p.appendChild(document.createTextNode(" "));
        p.appendChild(el("span", { class: "text-amber font-600", text: rel.state + " your target band" }));
        p.appendChild(document.createTextNode("."));
      }
    }
    // Practice-trend clause — a second sentence, and only when the honest
    // thresholds hold (3+ clustered sessions trending toward band). Sparse or
    // noisy practice history adds nothing here.
    var trend = M.practiceTrend(M.clusterPractice(ctx.state.practiceRecords), band);
    if (trend) {
      p.appendChild(document.createTextNode(" Your practice medians have "));
      p.appendChild(el("span", {
        class: "mono", style: "color:var(--chalk)",
        text: (trend.rising ? "climbed " : "eased ") + trend.movedHz + " Hz",
      }));
      p.appendChild(document.createTextNode(" toward your band " + trendSpanLabel(trend.spanDays) + "."));
    }
    return p;
  }

  // "Hear your progress" ghost entry — a deep link into Studio's A/B compare
  // (earliest vs latest analyzed take). Only earns a place in the hero once the
  // eligibility threshold holds (≥2 analyzed sessions ≥14 days apart, per
  // home-math.compareEligible); returns null otherwise so it stays hidden.
  function hearProgressButton(ctx) {
    var pair = M.compareEligible(ctx.state.sessions);
    if (!pair) return null;
    var arg = window.vaCompareLogic
      ? window.vaCompareLogic.compareArg(pair.aId, pair.bId)
      : "analyze/" + pair.aId + "/vs/" + pair.bId;
    return el("a", {
      class: "btn-ghost rounded-xl px-4 h-11 flex items-center gap-2 text-sm",
      attrs: { href: "#" + arg, title: "Compare your earliest and latest takes" },
      children: [
        actionIcon("play"),
        el("span", { text: "Hear your progress" }),
      ],
    });
  }

  function renderHero(block, ctx) {
    var picker = el("input", { attrs: { type: "file", accept: ".wav,.mp3,.aiff,.aif", multiple: "", hidden: "" } });
    picker.addEventListener("change", function () {
      if (picker.files && picker.files.length) ctx.upload(picker.files);
      picker.value = "";
    });
    return el("section", {
      class: "reveal flex flex-col md:flex-row md:items-end md:justify-between gap-6 pt-10 pb-9",
      attrs: { "data-block": "hero" },
      children: [
        el("div", { children: [
          el("p", { class: "kicker mb-3", text: todayLabel() }),
          el("h1", { class: "text-[2rem] leading-tight font-700 tracking-tight", text: "Welcome back." }),
          heroSubline(ctx),
        ] }),
        el("div", { class: "flex items-center gap-3", children: [
          hearProgressButton(ctx),
          el("label", {
            class: "btn-ghost rounded-xl px-4 h-11 flex items-center gap-2 text-sm cursor-pointer",
            children: [
              actionIcon("upload"),
              el("span", { text: "Upload recordings" }),
              picker,
            ],
          }),
          el("a", {
            class: "btn-amber rounded-xl px-5 h-11 flex items-center gap-2 text-sm",
            attrs: { href: "#practice" },
            children: [
              actionIcon("mic"),
              el("span", { text: "Start practice" }),
            ],
          }),
        ] }),
      ],
    });
  }

  function renderStrip(block, ctx) {
    var keys = block.fields && block.fields.length ? block.fields : CHANNELS.map(function (c) { return c.key; });
    var cells = keys
      .map(function (key) { var ch = channelByKey(key); return ch ? channelCell(ch, ctx) : null; })
      .filter(Boolean);
    return el("section", {
      class: "reveal rule pt-7 pb-8",
      attrs: { "data-block": "standing_strip" },
      children: [
        el("p", { class: "kicker mb-6", text: "Standing · last 30 days" }),
        el("div", { class: "score grid grid-cols-1 sm:grid-cols-3 gap-y-8", children: cells }),
      ],
    });
  }

  // A single addable metric channel (Customize "+ Add block"). Renders one cell
  // for its chosen field, reusing the channel metadata; falls back to median
  // pitch if the field isn't a known home channel.
  function renderMetricChannel(block, ctx) {
    var channel = channelByKey((block.fields && block.fields[0]) || "f0") || CHANNELS[0];
    return el("section", {
      class: "reveal rule pt-7 pb-8",
      attrs: { "data-block": "metric_channel" },
      children: [
        el("p", { class: "kicker mb-6", text: channel.label }),
        el("div", { class: "score max-w-[20rem]", children: [channelCell(channel, ctx)] }),
      ],
    });
  }

  // The chart's segmented control is live (UX review F1): Pitch/Resonance
  // switch the plotted metric for this visit, 30d narrows the range. The
  // Customize "Field" dropdown still sets the *saved* default; the toggles
  // are a transient view on top of it (cleared when a new default is saved).
  function progressToggle(label, active, title, onClick) {
    return el("button", {
      class: "px-3 py-1.5 rounded-lg font-600" + (active ? "" : " text-fog2"),
      text: label,
      attrs: { type: "button", "aria-pressed": active ? "true" : "false", title: title },
      style: active
        ? "border:1px solid var(--line); color:var(--chalk)"
        : "border:1px solid transparent",
      on: { click: onClick },
    });
  }

  // Chart subtitle naming whichever series are actually plotted — "Across your
  // last 5 analyzed recordings · 3 practice sessions · shaded band = your
  // target". A practice-only chart names only the practice sessions.
  function progressSubtitle(analyzedCount, practiceCount, range30d) {
    var described = [];
    if (analyzedCount) {
      described.push(analyzedCount + " analyzed recording" + (analyzedCount === 1 ? "" : "s"));
    }
    if (practiceCount) {
      described.push(practiceCount + " practice session" + (practiceCount === 1 ? "" : "s"));
    }
    if (!described.length) {
      return (range30d ? "Last 30 days · no takes yet" : "No takes yet")
        + " · shaded band = your target";
    }
    var scope = range30d ? "Last 30 days · " : "Across your last ";
    return scope + described.join(" · ") + " · shaded band = your target";
  }

  function similaritySubtitle(trajectory, count, range30d) {
    var ref = trajectory && trajectory.reference;
    var label = ref && ref.label ? " (“" + ref.label + "”)" : "";
    var referenceText = ref && ref.kind === "speaker_reference"
      ? "your saved self-reference" + label
      : "your earliest compatible saved voice" + label;
    var scope = range30d ? "Last 30 days · " : "Across ";
    var countText = count + " similarity-enabled recording" + (count === 1 ? "" : "s");
    return scope + countText + " · similarity to " + referenceText
      + " · higher means more alike · not a gender score";
  }

  function renderProgress(block, ctx) {
    var savedField = (block.fields && block.fields[0]) || "f0";
    var field = state.progressView.field || savedField;
    var similarityPoints = M.similaritySeries(ctx.state.similarityTrajectory);
    var hasSimilarity = similarityPoints.length >= 2;
    if (field === SIMILARITY_CHANNEL.key && !hasSimilarity) {
      field = savedField;
      state.progressView.field = null;
    }
    var channel = channelByKey(field) || CHANNELS[0];
    var isSimilarity = channel.key === SIMILARITY_CHANNEL.key;
    var range30d = state.progressView.range30d;
    // Oldest -> newest, only sessions that carry this headline.
    var points = isSimilarity ? similarityPoints : ctx.state.sessions
      .filter(function (s) { return s.headlines && s.headlines[channel.key] != null; })
      .map(function (s) { return { t: s.timestamp, v: s.headlines[channel.key], method: window.vaCompareLogic.methodVersion(s, channel.key) }; })
      .reverse();
    if (range30d) points = M.filterRecentPoints(points, 30, Date.now());
    // Practice sessions (clustered) plotted as a second series: per-cluster
    // medians for this channel (pitch or, on the Resonance toggle, dispersion).
    var practicePoints = isSimilarity
      ? []
      : M.practiceSeries(M.clusterPractice(ctx.state.practiceRecords), channel.key);
    if (range30d) practicePoints = M.filterRecentPoints(practicePoints, 30, Date.now());

    // The chart renders when EITHER series has enough points: a practice-heavy
    // user with fewer than two analyzed uploads still sees their practice
    // sessions plotted — they're exactly who the practice series is for.
    var body;
    if (points.length < 2 && practicePoints.length < 2) {
      body = el("p", {
        class: "text-fog2 text-sm py-8",
        text: range30d
          ? isSimilarity
            ? "Fewer than two similarity-enabled takes in the last 30 days — switch 30d off to see your full history."
            : "Fewer than two analyzed takes in the last 30 days — switch 30d off to see your full history."
          : isSimilarity
            ? "Two or more recordings with speaker embeddings will plot your self-similarity over time here."
            : "Two or more analyzed recordings (or practice sessions) will plot your "
              + channel.label.toLowerCase() + " over time here.",
      });
    } else {
      body = buildTrendChart(
        points,
        practicePoints,
        isSimilarity ? null : channelBand(channel, ctx.state.targets),
        channel
      );
    }
    var toggleChildren = [
      progressToggle("Pitch", channel.key === "f0", "Plot median pitch", function () {
        state.progressView.field = "f0";
        render();
      }),
      progressToggle("Resonance", channel.key === "formant_dispersion", "Plot resonance (formant dispersion)", function () {
        state.progressView.field = "formant_dispersion";
        render();
      }),
    ];
    if (hasSimilarity) {
      toggleChildren.push(
        progressToggle("Similarity", isSimilarity, "Plot similarity to your own saved voice", function () {
          state.progressView.field = SIMILARITY_CHANNEL.key;
          render();
        })
      );
    }
    toggleChildren.push(
      progressToggle("30d", range30d, "Only the last 30 days", function () {
        state.progressView.range30d = !range30d;
        render();
      })
    );
    var toggles = el("div", {
      class: "flex items-center gap-1 text-xs",
      attrs: { role: "group", "aria-label": "Trend chart metric and range" },
      children: toggleChildren,
    });
    return el("section", {
      class: "reveal rule pt-7 pb-9",
      attrs: { "data-block": "progress_chart" },
      children: [
        el("div", { class: "flex items-center justify-between mb-5 flex-wrap gap-3", children: [
          el("div", { children: [
            el("p", { class: "kicker", text: channel.label + " over time" }),
            el("p", {
              class: "text-xs mt-2 text-fog2",
              text: isSimilarity
                ? similaritySubtitle(ctx.state.similarityTrajectory, points.length, range30d)
                : progressSubtitle(points.length, practicePoints.length, range30d),
            }),
          ] }),
          toggles,
        ] }),
        body,
      ],
    });
  }

  // The chart overlays two series on one shared TIME axis: the analyzed-session
  // line (amber) and, when practice records exist, a practice-session series
  // (azure) of per-cluster medians. A shared time axis is what lets the two be
  // read against each other honestly — practice sessions land at their real
  // dates, not evenly spaced. Either series may be empty (a single-series
  // chart renders without a legend); both series come in oldest -> newest.
  function buildTrendChart(points, practicePoints, band, channel) {
    practicePoints = practicePoints || [];
    var W = 760, H = 250, padL = 56, padR = 52, padT = 20, padB = 40;
    var values = points.map(function (p) { return p.v; })
      .concat(practicePoints.map(function (p) { return p.v; }));
    var domain = channel.key === SIMILARITY_CHANNEL.key
      ? M.similarityDomain(values)
      : M.trendDomain(values, band);
    var lo = domain.lo, hi = domain.hi;
    function timeOf(p) { return Date.parse(p.t); }
    var times = points.map(timeOf).concat(practicePoints.map(timeOf))
      .filter(function (t) { return !isNaN(t); });
    var tMin = Math.min.apply(null, times), tMax = Math.max.apply(null, times);
    function x(t) {
      if (tMax === tMin) return padL + (W - padL - padR) / 2;
      return padL + (t - tMin) / (tMax - tMin) * (W - padL - padR);
    }
    function y(v) { return padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB); }

    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, class: "w-full", style: "height:auto", "aria-label": channel.label + " trend" });

    if (band) {
      var yTop = y(band[1]), yBot = y(band[0]);
      svg.appendChild(svgEl("rect", { x: padL, y: yTop, width: W - padL - padR, height: Math.max(0, yBot - yTop), fill: "var(--mint)", opacity: "0.1" }));
      var bandLabelYs = []; // skip a band label that would overlap the other (V1)
      [band[1], band[0]].forEach(function (b) {
        svg.appendChild(svgEl("line", { x1: padL, y1: y(b), x2: W - padR, y2: y(b), stroke: "var(--mint)", "stroke-opacity": "0.4", "stroke-width": "1", "stroke-dasharray": "3 4" }));
        var ly = y(b) + 3;
        var collides = bandLabelYs.some(function (py) { return Math.abs(py - ly) < 11; });
        if (collides) return;
        bandLabelYs.push(ly);
        var lbl = svgEl("text", { x: W - padR + 4, y: ly, "font-size": "10", fill: "var(--mint-ink)", "font-family": "var(--font-mono)" });
        lbl.textContent = fmt(b, channel.digits);
        svg.appendChild(lbl);
      });
    }
    // baseline axis
    svg.appendChild(svgEl("line", { x1: padL, y1: H - padB, x2: W - padR, y2: H - padB, stroke: "var(--line)", "stroke-width": "1" }));

    // Left-margin value ticks (domain bottom / middle / top) keep off-band —
    // and band-less — charts readable; the right edge only labels the band.
    [lo, (lo + hi) / 2, hi].forEach(function (v) {
      var tick = svgEl("text", {
        x: padL - 8, y: y(v) + 3, "font-size": "10",
        fill: "var(--fog-2)", "font-family": "var(--font-mono)", "text-anchor": "end",
      });
      tick.textContent = fmt(v, channel.digits);
      svg.appendChild(tick);
    });

    // X-axis date labels: first take, the middle one (5+ points), and the
    // latest in amber (the prototype's "now" anchor, but honest about when
    // the take actually happened). Labels come from the series that is
    // actually drawn as a line: a lone analyzed point must not own the axis
    // when the plotted practice series spans it (and a practice-only chart
    // labels from the practice series). Drawn in priority order (latest,
    // first, mid) with a horizontal collision guard — the time axis can pile
    // takes onto nearly the same x (several takes one day, then a long gap),
    // where the old evenly-spaced axis could not.
    var labelPts = points.length >= 2 ? points
      : practicePoints.length ? practicePoints : points;
    var latestIdx = labelPts.length - 1;
    var xLabelIdx = [];
    if (labelPts.length > 1) xLabelIdx.push(latestIdx);
    if (labelPts.length) xLabelIdx.push(0);
    var midIdx = Math.floor(latestIdx / 2);
    if (labelPts.length >= 5 && midIdx !== 0 && midIdx !== latestIdx) xLabelIdx.push(midIdx);
    var xLabelXs = [];
    xLabelIdx.forEach(function (i) {
      var isLatest = i === latestIdx && labelPts.length > 1;
      var when = dateLabel(labelPts[i].t);
      var t = timeOf(labelPts[i]);
      if (!when || isNaN(t)) return;
      var lx = x(t);
      if (xLabelXs.some(function (px) { return Math.abs(px - lx) < 64; })) return;
      xLabelXs.push(lx);
      var lbl = svgEl("text", {
        x: lx, y: H - padB + 20, "font-size": "10",
        fill: isLatest ? "var(--amber-ink)" : "var(--fog-2)",
        "font-family": "var(--font-mono)",
        "text-anchor": i === 0 ? "start" : isLatest ? "end" : "middle",
      });
      lbl.textContent = when;
      svg.appendChild(lbl);
    });

    // Practice series first, so the analyzed line reads on top of it.
    if (practicePoints.length) {
      var pd = practicePoints
        .filter(function (p) { return !isNaN(timeOf(p)); })
        .map(function (p, i) { return (i === 0 ? "M" : "L") + x(timeOf(p)).toFixed(1) + "," + y(p.v).toFixed(1); })
        .join(" ");
      svg.appendChild(svgEl("path", { d: pd, fill: "none", stroke: "var(--azure)", "stroke-width": "1.6", "stroke-linecap": "round", "stroke-linejoin": "round", "stroke-dasharray": "2 4", opacity: "0.9" }));
      practicePoints.forEach(function (p) {
        var t = timeOf(p);
        if (isNaN(t)) return;
        svg.appendChild(svgEl("circle", { cx: x(t), cy: y(p.v), r: "3", fill: "var(--azure)", stroke: "var(--ink)", "stroke-width": "1.5" }));
      });
    }

    var drawn = points.filter(function (p) { return !isNaN(timeOf(p)); });
    if (drawn.some(function (p, i) { return i > 0 && p.method !== drawn[i - 1].method; })) {
      var methodNotice = svgEl("text", { x: "20", y: "14", fill: "var(--fog)", "font-size": "10" });
      methodNotice.textContent = "Method changed · disconnected measurements";
      svg.appendChild(methodNotice);
    }
    if (drawn.length) {
      var d = drawn.map(function (p, i) { return (i === 0 || p.method !== drawn[i - 1].method ? "M" : "L") + x(timeOf(p)).toFixed(1) + "," + y(p.v).toFixed(1); }).join(" ");
      svg.appendChild(svgEl("path", { d: d, fill: "none", stroke: "var(--amber-ink)", "stroke-width": "2.4", "stroke-linecap": "round", "stroke-linejoin": "round" }));
      drawn.forEach(function (p, i) {
        var last = i === drawn.length - 1;
        svg.appendChild(svgEl("circle", { cx: x(timeOf(p)), cy: y(p.v), r: last ? "5" : "3.2", fill: last ? "var(--amber-ink)" : "var(--ink)", stroke: "var(--amber-ink)", "stroke-width": "2" }));
      });
    }

    // Legend only when BOTH series are present — it exists to tell the two
    // apart; a single-series chart (either kind) needs no key. Drawn last so
    // it sits above the plot.
    if (practicePoints.length && points.length) {
      var legend = [
        { color: "var(--amber-ink)", label: "Analyzed" },
        { color: "var(--azure)", label: "Practice" },
      ];
      var lx = padL;
      legend.forEach(function (entry) {
        svg.appendChild(svgEl("rect", { x: lx, y: 4, width: 9, height: 9, rx: 2, fill: entry.color }));
        var text = svgEl("text", { x: lx + 13, y: 12, "font-size": "10", fill: "var(--fog-2)", "font-family": "var(--font-mono)" });
        text.textContent = entry.label;
        svg.appendChild(text);
        lx += 18 + entry.label.length * 6.2;
      });
    }
    return svg;
  }

  function statusPill(status) {
    var map = { ready: "pill-ready", analyzing: "pill-analyzing", queued: "pill-queued", error: "pill-queued" };
    var label = { ready: "Ready", analyzing: "Analyzing", queued: "Queued", error: "Failed" };
    return el("span", { class: "pill " + (map[status] || "pill-queued"), text: label[status] || status });
  }

  // "Jun 7" (with the year when it differs) — six identical
  // realtime-session.wav rows were indistinguishable without it (review U9).
  var dateLabel = F.dateLabel;

  function recordingRow(session) {
    var hl = session.headlines || {};
    var meta = [];
    var when = dateLabel(session.timestamp);
    if (when) {
      meta.push(el("span", { class: "mono", text: when }));
      meta.push(el("span", { text: "·" }));
    }
    meta.push(el("span", { class: "mono", text: clock(session.duration_seconds) }));
    if (hl.f0 != null) {
      meta.push(el("span", { text: "·" }));
      meta.push(el("span", { class: "mono text-fog", text: F.medianHz(hl.f0) }));
    }
    var open = el("button", {
      class: "btn-amber rounded-lg px-3 h-8 grid place-items-center text-xs font-700",
      text: "Open in Studio",
      attrs: { type: "button" },
      on: {
        click: function () {
          if (window.VocalAnalyzerApp && window.VocalAnalyzerApp.openSession) {
            window.VocalAnalyzerApp.openSession(session.id);
          } else {
            window.location.hash = "analyze";
          }
        },
      },
    });
    var pos = hl.f0 == null ? null : Math.max(4, Math.min(96, ((hl.f0 - 90) / 170) * 100));
    // The raw name stays in the hover title (displayName folds live-mic
    // takes to "Live session").
    var rawName = session.label || session.filename || session.id;
    var displayName = F.displayName(session);
    return el("div", {
      class: "row-rec flex items-center gap-4 py-4",
      children: [
        el("span", { class: "tick", style: "background:var(--mint)" }),
        el("div", {
          class: "min-w-0 flex-1",
          children: [
            el("div", { class: "flex items-center gap-2.5", children: [el("span", { class: "font-600 truncate", text: displayName, attrs: { title: rawName } }), statusPill("ready")] }),
            // Wraps like clusterRow's meta line. The `min-w-0 flex-1` box
            // shrinks, but these spans stop at their min-content width, so
            // once those widths sum past the box an unwrapped line overflows
            // it and paints over the `shrink-0` row actions (#475).
            el("div", { class: "mt-1 flex items-center gap-3 text-xs text-fog2 flex-wrap", children: meta }),
          ],
        }),
        pos == null ? null : el("div", { class: "hidden sm:block w-28", children: [
          el("div", { class: "pos", children: [el("b", { style: "left:" + pos.toFixed(1) + "%" })] }),
        ] }),
        el("div", { class: "shrink-0 flex items-center gap-1.5", children: [
          open,
          deleteRowButton(displayName, function () { deleteSessionRow(session.id, displayName); }),
        ] }),
      ],
    });
  }

  // Quiet per-row destructive affordance, same pattern as the Studio
  // library: hover/focus-revealed ×, named target, window.confirm gate.
  function deleteRowButton(label, onConfirmedDelete) {
    return el("button", {
      class: "row-del",
      text: "×",
      attrs: { type: "button", title: "Delete " + label, "aria-label": "Delete " + label },
      on: { click: onConfirmedDelete },
    });
  }

  function reportDeleteError(message, err) {
    console.warn(message, err);
    state.deleteError = message;
    render();
  }

  // Throwable Error carrying the HTTP status — one copy, in home-logic.js,
  // shared with the extracted practice-delete chain so the auth-refusal
  // semantics (#446) can't drift between the two delete paths.
  var httpError = HL.httpError;

  // The shared auth-refusal message (points at Settings → Remote access), or
  // null for non-auth failures so each catch keeps its own copy.
  function authDeleteMessage(err) {
    return window.vaAuthFetch
      ? window.vaAuthFetch.authErrorMessage(err && err.status)
      : null;
  }

  // Optimistic local-state removal after the server confirms a delete: drop the
  // practice record and/or session from the cached lists so the row leaves the
  // screen immediately, before (and independently of) the reconciling refresh.
  // Without this a transient failure of the post-delete refresh left a
  // server-confirmed-gone row lingering with only a console.warn (#347). The
  // keep-the-cache policy still governs ambient refreshes — this runs ONLY on a
  // confirmed destructive action.
  function pruneDeleted(recordId, sessionId) {
    // An ambient GET for either list may already be in flight, coalesced by
    // vaDedupFetch — its response predates the delete, and the reconciling
    // refresh() below would SHARE that stale promise and resurrect the pruned
    // row. Invalidate both entries so post-delete reconciliation always
    // fetches fresh (in-flight coalescing is for ambient bursts, not for
    // reads that must observe a write).
    if (window.vaDedupFetch) {
      window.vaDedupFetch.invalidate(api.listSessions());
      window.vaDedupFetch.invalidate(api.practiceRecords());
      window.vaDedupFetch.invalidate(api.similarityTrajectory());
    }
    if (sessionId != null) state.sessionLoadEpoch += 1;
    if (recordId != null) {
      state.practiceRecords = state.practiceRecords.filter(function (r) {
        return r.id !== recordId;
      });
    }
    if (sessionId != null) {
      state.sessions = state.sessions.filter(function (s) { return s.id !== sessionId; });
      state.similarityTrajectory = M.pruneSimilarityTrajectory(
        state.similarityTrajectory,
        sessionId
      );
    }
    render();
  }

  function deleteSessionRow(sessionId, label) {
    if (!window.confirm('Delete "' + label + '"? This removes its analysis and audio.')) return;
    fetch(api.deleteSession(sessionId), { method: "DELETE" })
      .then(function (resp) {
        if (!resp.ok && resp.status !== 404) throw httpError(resp.status);
        state.deleteError = null;
        // Server confirmed: drop the row now so a failed refresh can't leave it
        // lingering (#347); refresh() reconciles to the fetched truth.
        pruneDeleted(null, sessionId);
        // Coalesced refresh, not a bare loadSessions(): one repaint after the
        // lists settle. The raw reload repainted once per fetch — and the probe
        // pass marking the now-dangling practice link repainted again, so a
        // single delete visibly rebuilt the page two or three times.
        // The Studio rail lists the same sessions; refreshing it here rides
        // the SAME deduped /sessions request (it used to go stale and offer
        // the deleted take, which then 404'd on open).
        refreshStudioRail();
        return refresh();
      })
      .catch(function (err) {
        reportDeleteError(
          authDeleteMessage(err) || "Couldn't delete the recording — try again.",
          err
        );
      });
  }

  function refreshStudioRail() {
    if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.refresh();
  }

  function deletePracticeRow(rec, sessionId) {
    var msg = sessionId
      ? "Delete this practice entry and its full analysis?"
      : "Delete this practice entry?";
    if (!window.confirm(msg)) return;
    // The branchy chain (record-then-linked-session, 404 tolerance, auth-aware
    // which-half messaging) lives in home-logic.js so it can be node-tested;
    // home.js just orchestrates state + refresh around it. sessionId is null
    // for an orphaned record (see linkedSessionId), so only the record is
    // deleted. Chain rejections carry .status and .recordDeleted, and their
    // .message already routed 401/403 through vaAuthFetch.authErrorMessage
    // (the #446 Settings → Remote access copy) before the generic delete copy.
    HL.deletePracticeChain(fetch, api, rec, sessionId)
      .then(function () {
        state.deleteError = null;
        // Server confirmed both legs: drop the record + its linked session now
        // so a failed refresh can't leave the row lingering (#347).
        pruneDeleted(rec.id, sessionId);
        refreshStudioRail(); // may have deleted a linked session — same deduped request
        return refresh();
      })
      .catch(function (err) {
        // Only chain rejections carry a user-facing .message; anything else
        // (a throw from the post-confirm steps above) must not surface a raw
        // internal error string as "couldn't delete" copy.
        var fromChain = err && typeof err.recordDeleted === "boolean";
        reportDeleteError(
          fromChain ? err.message : "Couldn't delete the practice entry — try again.",
          err
        );
        // Partial failure: the record IS gone (err.recordDeleted), so drop it
        // now — but NOT the session, which the failing leg left in place and
        // must resurface as its own row. Then refresh either way: after a
        // partial failure the merged row is stale, and the orphaned session
        // needs its own row — with its own delete — right now. refresh()
        // reloads both lists and repaints them together.
        if (fromChain && err.recordDeleted) pruneDeleted(rec.id, null);
        refreshStudioRail();
        refresh();
      });
  }

  // A saved practice session, presented inside the same Recordings list as
  // analysis takes (one stream of activity, not two lists). It keeps its
  // practice metadata — exercise label, % in target — and the same pitch
  // position strip. When the take saved a full analysis (sessionId), the row
  // carries the same Open in Studio action as a recording; the bare session
  // row is folded away by mergedActivity so one take never shows twice.
  function practiceRow(rec, sessionId, analyzing) {
    var meta = [];
    var when = dateLabel(rec.timestamp);
    if (when) {
      meta.push(el("span", { class: "mono", text: when }));
      meta.push(el("span", { text: "·" }));
    }
    meta.push(el("span", { class: "mono", text: clock(rec.duration_seconds) }));
    if (rec.percent_in_target != null) {
      meta.push(el("span", { text: "·" }));
      meta.push(el("span", { class: "mono text-fog", text: Math.round(rec.percent_in_target) + "% in target" }));
    }
    if (rec.median_pitch_hz != null) {
      meta.push(el("span", { text: "·" }));
      meta.push(el("span", { class: "mono text-fog", text: F.medianHz(rec.median_pitch_hz) }));
    }
    var pos = rec.median_pitch_hz == null
      ? null
      : Math.max(4, Math.min(96, ((rec.median_pitch_hz - 90) / 170) * 100));
    var open = !sessionId ? null : el("button", {
      class: "btn-amber rounded-lg px-3 h-8 grid place-items-center text-xs font-700",
      text: "Open in Studio",
      attrs: { type: "button" },
      on: {
        click: function () {
          if (window.VocalAnalyzerApp && window.VocalAnalyzerApp.openSession) {
            window.VocalAnalyzerApp.openSession(sessionId);
          } else {
            window.location.hash = "analyze";
          }
        },
      },
    });
    return el("div", {
      class: "row-rec flex items-center gap-4 py-4",
      children: [
        el("span", { class: "tick", style: "background:var(--azure)" }),
        el("div", { class: "min-w-0 flex-1", children: [
          el("div", { class: "flex items-center gap-2.5", children: [
            el("span", { class: "font-600 truncate", text: rec.exercise || "Free practice" }),
            el("span", { class: "pill pill-queued", text: "Practice" }),
            // The linked full analysis is still running — say so instead of
            // silently omitting the Open button (which read as a bug).
            analyzing ? statusPill("analyzing") : null,
          ] }),
          // Wraps for the same reason as recordingRow's, with one more field
          // to fit: date, duration, % in target and median (#475).
          el("div", { class: "mt-1 flex items-center gap-3 text-xs text-fog2 flex-wrap", children: meta }),
        ] }),
        pos == null ? null : el("div", { class: "hidden sm:block w-28", children: [
          el("div", { class: "pos", children: [el("b", { style: "left:" + pos.toFixed(1) + "%" })] }),
        ] }),
        el("div", { class: "shrink-0 flex items-center gap-1.5", children: [
          open,
          deleteRowButton(rec.exercise || "Free practice", function () { deletePracticeRow(rec, sessionId); }),
        ] }),
      ],
    });
  }

  // "Δ vs last time" for a clustered session's median % in target. Supportive,
  // never punitive: a rise reads mint, a dip stays neutral fog (no rust / no
  // failure framing), a flat change reads "steady". Omitted entirely when
  // there's no earlier same-exercise session to compare against (delta null).
  function clusterDeltaBadge(delta) {
    if (delta == null || isNaN(delta)) return null;
    var rounded = Math.round(delta);
    if (rounded === 0) {
      return el("span", { class: "mono text-fog2", text: "steady vs last time" });
    }
    var up = rounded > 0;
    return el("span", {
      class: "mono " + (up ? "delta-up" : "text-fog2"),
      attrs: { title: "Median time in target vs your previous " + "session of this exercise" },
      text: (up ? "▲ " : "▼ ") + Math.abs(rounded) + "% vs last time",
    });
  }

  // A clustered practice session (more than one take of the same exercise on
  // the same day) rendered as ONE legible row — exercise, take count, total
  // time, median % in target, and the delta vs the previous same-exercise
  // session — expandable to the individual takes (each keeping its own Open in
  // Studio / delete via practiceRow). This is what turns the wall of dozens of
  // near-identical rows (and the duplicate records seen in the wild) into a
  // scannable list. `resolve(rec)` maps a take to its {sessionId, analyzing}.
  function clusterRow(cluster, resolve, ctx) {
    var expanded = !!ctx.state.expandedClusters[cluster.key];
    var label = cluster.exercise || "Free practice";
    var anyAnalyzing = cluster.takes.some(function (t) { return resolve(t).analyzing; });
    var meta = [];
    var when = dateLabel(cluster.takes[0] && cluster.takes[0].timestamp);
    if (when) {
      meta.push(el("span", { class: "mono", text: when }));
      meta.push(el("span", { text: "·" }));
    }
    meta.push(el("span", { class: "mono", text: cluster.takeCount + " takes" }));
    meta.push(el("span", { text: "·" }));
    meta.push(el("span", { class: "mono", text: clock(cluster.totalSeconds) }));
    if (cluster.medianPercentInTarget != null) {
      meta.push(el("span", { text: "·" }));
      meta.push(el("span", {
        class: "mono text-fog",
        text: "median " + Math.round(cluster.medianPercentInTarget) + "% in target",
      }));
    }
    var delta = clusterDeltaBadge(cluster.deltaPercentInTarget);
    if (delta) {
      meta.push(el("span", { text: "·" }));
      meta.push(delta);
    }
    var pos = cluster.medianPitchHz == null
      ? null
      : Math.max(4, Math.min(96, ((cluster.medianPitchHz - 90) / 170) * 100));
    var toggle = el("button", {
      class: "grid place-items-center rounded-lg shrink-0",
      style: "width:2rem;height:2rem;border:1px solid var(--line-2);color:var(--fog);"
        + "transition:transform .2s" + (expanded ? ";transform:rotate(180deg)" : ""),
      attrs: {
        type: "button",
        "aria-expanded": expanded ? "true" : "false",
        title: expanded ? "Hide takes" : "Show all " + cluster.takeCount + " takes",
        "aria-label": (expanded ? "Collapse " : "Expand ") + label + " session takes",
      },
      on: { click: function () {
        ctx.state.expandedClusters[cluster.key] = !expanded;
        render();
      } },
      children: [actionIcon("chevron")],
    });
    var collapsed = el("div", {
      class: "row-rec flex items-center gap-4 py-4",
      children: [
        el("span", { class: "tick", style: "background:var(--azure)" }),
        el("div", { class: "min-w-0 flex-1", children: [
          el("div", { class: "flex items-center gap-2.5", children: [
            el("span", { class: "font-600 truncate", text: label }),
            el("span", { class: "pill pill-queued", text: "Practice" }),
            anyAnalyzing ? statusPill("analyzing") : null,
          ] }),
          el("div", { class: "mt-1 flex items-center gap-3 text-xs text-fog2 flex-wrap", children: meta }),
        ] }),
        pos == null ? null : el("div", { class: "hidden sm:block w-28", children: [
          el("div", { class: "pos", children: [el("b", { style: "left:" + pos.toFixed(1) + "%" })] }),
        ] }),
        el("div", { class: "shrink-0 flex items-center gap-1.5", children: [toggle] }),
      ],
    });
    var children = [collapsed];
    if (expanded) {
      var takeRows = cluster.takes.map(function (t) {
        var r = resolve(t);
        return practiceRow(t, r.sessionId, r.analyzing);
      });
      children.push(el("div", {
        class: "pl-4",
        style: "margin-left:0.875rem;border-left:1px solid var(--line)",
        children: takeRows,
      }));
    }
    return el("div", { attrs: { "data-cluster": cluster.key }, children: children });
  }

  function inflightRow(job, id) {
    var detail;
    if (job.status === "error") {
      detail = el("span", { class: "text-xs", style: "color:var(--rust)", text: job.message || "Analysis failed" });
    } else {
      // The bar fill + progress label carry data hooks so a progress frame can
      // patch just this row (patchInflightRow) instead of rebuilding the surface.
      detail = el("div", {
        class: "mt-2 flex items-center gap-3",
        children: [
          el("div", { class: "bar flex-1 max-w-[260px]", children: [
            el("i", { style: "width:" + (job.percent || 8) + "%", attrs: { "data-inflight-bar": "" } }),
          ] }),
          el("span", { class: "text-xs text-fog2", text: job.progress || "queued", attrs: { "data-inflight-progress": "" } }),
        ],
      });
    }
    return el("div", {
      class: "row-rec flex items-center gap-4 py-4",
      attrs: id == null ? {} : { "data-inflight": String(id) },
      children: [
        el("span", { class: "tick", style: "background:var(--" + (job.status === "error" ? "rust" : "amber-fill") + ")" }),
        el("div", {
          class: "min-w-0 flex-1",
          children: [
            el("div", { class: "flex items-center gap-2.5", children: [el("span", { class: "font-600 truncate", text: job.filename }), statusPill(job.status === "error" ? "error" : "analyzing")] }),
            detail,
          ],
        }),
      ],
    });
  }

  // Shared dropzone (prototype parity): circled upload icon, "browse files"
  // as the visible affordance, format caption BELOW the box so the drop
  // target itself stays scannable.
  function dropzone(ctx) {
    var input = el("input", { attrs: { type: "file", accept: ".wav,.mp3,.aiff,.aif", multiple: "", hidden: "" } });
    input.addEventListener("change", function () {
      if (input.files && input.files.length) ctx.upload(input.files);
      input.value = "";
    });
    var circle = el("span", {
      class: "w-11 h-11 mx-auto mb-3 grid place-items-center rounded-full",
      style: "background:color-mix(in srgb, var(--amber-fill) 12%, transparent); "
        + "border:1px solid color-mix(in srgb, var(--amber-fill) 32%, transparent); "
        + "color:var(--amber-ink)",
      children: [actionIcon("upload", 20)],
    });
    return el("div", { children: [
      el("label", {
        class: "drop rounded-xl px-5 py-7 text-center cursor-pointer block",
        children: [
          circle,
          el("span", { class: "block font-600", text: "Drop recordings to analyze" }),
          el("span", { class: "block text-xs mt-1 text-fog2", children: [
            document.createTextNode("or "),
            el("span", { class: "text-amber", text: "browse files" }),
            document.createTextNode(" · multiple OK"),
          ] }),
          input,
        ],
      }),
      el("p", {
        class: "text-xs mt-3 leading-relaxed text-fog2",
        text: "WAV · MP3 · AIFF. Analyzed in the background with your saved defaults — they appear in Recordings as they finish.",
      }),
    ] });
  }

  // Dozens of saved practice takes must not bury real recordings: the merged
  // stream shows the newest few by default, with an explicit expander.
  var ACTIVITY_CAP = 6;

  function renderRecordings(block, ctx) {
    var rows = [];
    ctx.state.inflight.forEach(function (job, id) { rows.push(inflightRow(job, id)); });
    var sessions = ctx.state.sessions || [];
    var records = ctx.state.practiceRecords || [];
    // Which sessions are claimed by a saved take (folded into the practice row
    // so one take never shows twice) — the same rule mergedActivity applies.
    var sessionIds = {};
    sessions.forEach(function (s) { sessionIds[s.id] = true; });
    var claimed = {};
    records.forEach(function (r) {
      if (r.session_id && sessionIds[r.session_id]) claimed[r.session_id] = true;
    });
    // A take -> its resolved {sessionId, analyzing}. A session_id that isn't
    // (yet) a done session is "pending"; the job probe marks it analyzing.
    function resolve(rec) {
      var linked = rec.session_id && sessionIds[rec.session_id] ? rec.session_id : null;
      var pending = rec.session_id && !linked ? rec.session_id : null;
      return {
        sessionId: linked,
        analyzing: !!(pending && ctx.state.practiceWatch[pending] === "analyzing"),
      };
    }
    // Practice-linked analyses still running count as analyzing alongside this
    // surface's own uploads, so the header number and the rows can't disagree.
    var pendingAnalyzing = 0;
    records.forEach(function (r) {
      var pending = r.session_id && !sessionIds[r.session_id] ? r.session_id : null;
      if (pending && ctx.state.practiceWatch[pending] === "analyzing") pendingAnalyzing += 1;
    });
    // One time-ordered stream: analysis takes and clustered practice sessions
    // interleave by when they happened. Practice takes group into per-day,
    // per-exercise sessions (one row per session, expandable to takes); a lone
    // take renders as a single practice row exactly as before.
    var items = M.clusterPractice(records).map(function (c) {
      return { kind: "cluster", at: c.at, cluster: c };
    });
    sessions.forEach(function (s) {
      if (claimed[s.id]) return; // its take carries this session in a cluster
      items.push({ kind: "session", at: Date.parse(s.timestamp) || 0, session: s });
    });
    items.sort(function (a, b) { return b.at - a.at; });
    var total = items.length;
    // Announce the refreshed list to the persistent polite live region: the
    // rows on screen counting the in-flight uploads (inflight.size) plus every
    // merged activity row (total), not just the capped slice — the honest count
    // of what the surface is showing, uploads included.
    updateRecordingsStatus(ctx.state.inflight.size + total);
    var capped = !ctx.state.showAllActivity && total > ACTIVITY_CAP;
    (capped ? items.slice(0, ACTIVITY_CAP) : items).forEach(function (item) {
      if (item.kind === "session") { rows.push(recordingRow(item.session)); return; }
      var c = item.cluster;
      if (c.takeCount === 1) {
        var r = resolve(c.takes[0]);
        rows.push(practiceRow(c.takes[0], r.sessionId, r.analyzing));
      } else {
        rows.push(clusterRow(c, resolve, ctx));
      }
    });
    var body;
    if (!rows.length) {
      body = el("p", { class: "text-fog2 text-sm py-6", text: ctx.state.loaded ? "No recordings yet — upload one below, or save a practice session." : "Loading…" });
    } else {
      body = el("div", { children: rows });
    }
    var expander = total <= ACTIVITY_CAP ? null : el("button", {
      class: "mt-5 text-xs nav-link",
      text: capped ? "Show all " + total + " recordings →" : "Show fewer ←",
      attrs: { type: "button", "aria-expanded": capped ? "false" : "true" },
      on: { click: function () {
        state.showAllActivity = !state.showAllActivity;
        render();
      } },
    });
    var side = el("aside", { class: "lg:pl-8 lg:border-l", style: "border-color:var(--line)", children: [
      dropzone(ctx),
      el("div", { class: "rule mt-7 pt-6", children: [
        el("p", { class: "kicker mb-3", text: "Practice loop" }),
        el("p", { class: "text-sm text-fog", text: "Practice uses your current target band, then Home tracks saved practice alongside recordings." }),
        el("a", { class: "btn-amber rounded-xl mt-4 h-10 inline-flex items-center justify-center gap-2 text-sm px-5", text: "Open practice", attrs: { href: "#practice" } }),
      ] }),
    ] });
    return el("section", {
      class: "reveal rule pt-7 pb-16",
      attrs: { "data-block": "recordings" },
      children: [
        el("div", { class: "grid grid-cols-1 lg:grid-cols-[1fr_320px]", children: [
          el("div", { class: "lg:pr-9", children: [
            el("div", { class: "flex items-center justify-between mb-4 flex-wrap gap-3", children: [
              el("p", { class: "kicker", text: "Recordings" }),
              el("div", { class: "flex items-center gap-3 text-xs text-fog2", children: [
                el("span", { text: (ctx.state.inflight.size + pendingAnalyzing) + " analyzing" }),
                el("button", { class: "mini-toggle" + (ctx.state.genderCoding === false ? " off" : ""), attrs: {
                  type: "button",
                  role: "switch",
                  "aria-checked": ctx.state.genderCoding === false ? "false" : "true",
                  title: "Gender coding overlays masculine / androgynous / feminine reference ranges on your charts. "
                    + "Click to turn it on or off for this page; the global default lives in Settings.",
                  "aria-label": "Gender coding on this page",
                }, on: { click: toggleGenderCoding }, children: [
                  el("span", { class: "dotx" }),
                  document.createTextNode(
                    // Read the saved setting, don't assert "on" before it loads.
                    ctx.state.genderCoding === null
                      ? "Gender coding"
                      : "Gender coding · " + (ctx.state.genderCoding ? "on" : "off")
                  ),
                ] }),
              ] }),
            ] }),
            !ctx.state.deleteError ? null : el("p", {
              class: "text-xs mb-3",
              style: "color:var(--rust)",
              text: ctx.state.deleteError,
            }),
            body,
            expander,
          ] }),
          side,
        ] }),
      ],
    });
  }

  function renderUpload(block, ctx) {
    return el("section", {
      class: "reveal rule pt-7 pb-9",
      attrs: { "data-block": "upload" },
      children: [
        el("p", { class: "kicker mb-4", text: "Add recordings" }),
        dropzone(ctx),
      ],
    });
  }

  function renderSuggested(block, ctx) {
    var latest = ctx.state.sessions[0];
    var f0 = latest && latest.headlines ? latest.headlines.f0 : null;
    var msg = M.suggestedFocus(f0, ctx.state.targets || {}).message;
    return el("section", {
      class: "reveal rule pt-7 pb-9",
      attrs: { "data-block": "suggested_focus" },
      children: [
        el("p", { class: "kicker mb-3", text: "Suggested focus" }),
        el("p", { class: "font-600 leading-snug max-w-[44rem]", text: msg }),
        el("a", { class: "btn-amber rounded-xl mt-4 h-10 inline-flex items-center justify-center gap-2 text-sm px-5", text: "Practice this", attrs: { href: "#practice" } }),
      ],
    });
  }

  function monthStatCell(value, label, amber) {
    return el("div", { children: [
      el("div", { class: "mono text-xl font-600" + (amber ? " text-amber" : ""), text: value }),
      el("div", { class: "text-[.6rem] kicker justify-center mt-1.5", text: label }),
    ] });
  }

  // A gentle consistency row: one dot per day of the current month, mint for
  // days with a saved practice take. Deliberately NOT streak-shaped — no red,
  // no "broken streak", just a neutral "N days this month" count. Missing days
  // are muted, never marked as failures.
  function practicedDotsRow(stats) {
    var practiced = {};
    stats.practicedDays.forEach(function (d) { practiced[d] = true; });
    var dots = [];
    for (var day = 1; day <= stats.daysInMonth; day++) {
      var on = !!practiced[day];
      dots.push(el("span", {
        attrs: { "aria-hidden": "true" },
        style: "width:8px;height:8px;border-radius:2px;display:inline-block;"
          + (on ? "background:var(--mint)" : "background:var(--line-2);opacity:.55"),
      }));
    }
    var count = stats.practicedDays.length;
    var noun = count === 1 ? " day this month" : " days this month";
    return el("div", { class: "mt-6 max-w-[22rem]", children: [
      el("div", {
        class: "flex flex-wrap gap-1.5",
        attrs: { role: "img", "aria-label": count + (count === 1 ? " day" : " days") + " practiced this month" },
        children: dots,
      }),
      el("p", { class: "text-xs text-fog2 mt-3", text: count + noun }),
    ] });
  }

  function renderMonthStats(block, ctx) {
    var stats = M.monthStats(ctx.state.sessions, ctx.state.practiceRecords, Date.now());
    return el("section", {
      class: "reveal rule pt-7 pb-9",
      attrs: { "data-block": "this_month" },
      children: [
        el("p", { class: "kicker mb-4", text: "This month" }),
        el("div", { class: "grid grid-cols-3 gap-3 text-center max-w-[22rem]", children: [
          monthStatCell(String(stats.sessions), "sessions"),
          monthStatCell(String(stats.streakDays), "day streak", stats.streakDays > 0),
          monthStatCell(M.practicedLabel(stats.practicedSeconds), "practiced"),
        ] }),
        practicedDotsRow(stats),
      ],
    });
  }

  D.registerBlock("hero", renderHero);
  D.registerBlock("standing_strip", renderStrip);
  D.registerBlock("progress_chart", renderProgress);
  D.registerBlock("recordings", renderRecordings);
  D.registerBlock("upload", renderUpload);
  D.registerBlock("suggested_focus", renderSuggested);
  D.registerBlock("metric_channel", renderMetricChannel);
  D.registerBlock("this_month", renderMonthStats);

  // suggested_focus is part of the default flow (prototype: the "Suggested
  // focus → Practice this" loop) — it must stay in the default layout or the
  // loop only exists for users who add it by hand in Customize.
  var DEFAULT_HOME_LAYOUT = [
    { id: "hero", type: "hero" },
    { id: "strip", type: "standing_strip", fields: ["f0", "formant_dispersion", "pitch_expressiveness"] },
    { id: "progress", type: "progress_chart", fields: ["f0"] },
    { id: "suggested", type: "suggested_focus" },
    { id: "recordings", type: "recordings" },
    { id: "month", type: "this_month" },
  ];

  // Shown by the loader when the preferences read fails or times out; the
  // recovery UI ("Reload and try again") keys off prefsError being set.
  var PREFS_UNAVAILABLE_COPY = "Your saved layout and units could not be loaded. "
    + "Reload to retry without showing incorrect defaults.";

  // ── state + rendering ─────────────────────────────────────────────────────
  var state = {
    // First-paint gate: stays false until prefs + the boot fetches settle, so
    // the surface shows one loader and then one real paint (never an empty or
    // "—"-filled pass that re-renders a beat later).
    ready: false,
    loaded: false, sessions: [], targets: {}, similarityTrajectory: null,
    inflight: new Map(), practiceRecords: [],
    // Bumped after a confirmed session delete so an older ambient sessions /
    // trajectory request cannot repaint the deleted take if it resolves late.
    sessionLoadEpoch: 0,
    // Latest warm refresh owns suppressRender and the final reconciliation.
    // Older overlapping activations may finish, but cannot release the paint
    // gate or probe against stale state after a newer visit began.
    refreshEpoch: 0,
    // Cold first paint never guesses saved layout/units. A failed or wedged
    // preference request keeps content gated and shows a recoverable message.
    prefsError: null,
    coldLoadEpoch: 0,
    // Snapshot the loaded display preference instead of consulting the store
    // during DOM construction. Activation synchronizes this before every real
    // paint, so a cold or warm Home visit cannot render the default Hz unit one
    // tick before persisted preferences settle.
    resonanceUnit: "dispersion_hz",
    paintedResonanceUnit: null,
    // Gender-coding display setting (config.toml show_classification); null
    // until the config loads so the pill doesn't claim a state it can't know.
    genderCoding: null,
    // Practice-linked jobs probed via GET /jobs/{id}: sessionId →
    // "probing" | "analyzing" | "done" | "gone". Distinguishes "the full
    // analysis is still running" (render an Analyzing pill + count it) from
    // a dangling session_id (deleted/failed → plain row, as before).
    practiceWatch: {},
    // Last row-delete failure, rendered above the recordings list.
    deleteError: null,
    // Transient per-visit expansion of the capped activity stream.
    showAllActivity: false,
    // Transient per-visit expansion of clustered practice sessions
    // (cluster key -> true). Reset each visit like showAllActivity.
    expandedClusters: {},
    // Transient trend-chart view (the live Pitch/Resonance/30d toggles, F1);
    // field:null means "use the block's saved field".
    progressView: { field: null, range30d: false },
    // Customize edit mode (PR 9)
    editing: false, draftLayout: null, catalog: null,
  };

  function syncHomePrefs(prefsState) {
    var resolved = prefsState && prefsState.display
      ? prefsState.display.resonance_unit : null;
    if (resolved !== "vtl_cm") resolved = "dispersion_hz";
    // No change signal needed: any unit change is observable as
    // state.paintedResonanceUnit !== state.resonanceUnit until the next
    // content paint records it.
    state.resonanceUnit = resolved;
  }

  function cloneLayout(blocks) {
    return (blocks || []).map(function (b) {
      return { id: b.id, type: b.type, fields: Array.isArray(b.fields) ? b.fields.slice() : [] };
    });
  }

  function ctx() { return { state: state, upload: uploadFiles, editing: state.editing }; }

  function loadPractice() {
    return getJson(api.practiceRecords())
      .then(function (data) { state.practiceRecords = data.items || []; render(); })
      // Keep the cached rows on any failure — Practice promises "View it on
      // Home", so a transient 5xx must not blank saved sessions out of the
      // merged list (the old !ok branch replaced them with [] unlogged).
      .catch(function (err) { console.warn("Practice records load failed; keeping the cached list.", err); });
  }

  // Effective gender coding for this surface via the shared resolver
  // (per-surface override → global config default). null (still unknown)
  // keeps the pill neutral rather than asserting a state it can't know.
  function loadDisplayConfig() {
    var G = window.vaGenderPrefs;
    if (!G) return Promise.resolve();
    return G.ready().then(function () {
      // No render() here: the resolver's notify already fired onPrefsChange
      // (which sets this and repaints); a second render doubled the paint.
      state.genderCoding = G.effective("home");
    });
  }

  // Live SSE follows keyed by session id, so a follow can be closed when its
  // practice record leaves the stream (deleted) instead of lingering.
  var practiceWatchers = {};

  // Resolve every unresolved practice session_id in the merged stream: probe
  // the job once, and if its analysis is still running, mark it analyzing +
  // follow its SSE to completion (then reload both lists so the row links
  // up). A job the server doesn't know (or that failed) is marked gone and
  // renders as before; CONNECTIVITY failures (probe network error, reconnect
  // cap) clear the bookkeeping instead, so the next refresh retries rather
  // than freezing the row unlinked forever. Runs after each refresh;
  // already-resolved ids are skipped.
  function probePendingAnalyses() {
    if (!window.vaJobEvents) return;
    var pending = {};
    M.mergedActivity(state.sessions, state.practiceRecords).forEach(function (entry) {
      if (entry.pendingSessionId) pending[entry.pendingSessionId] = true;
    });
    // Ids no longer in the stream (record deleted, or the row linked up):
    // close the follow and drop the bookkeeping.
    Object.keys(practiceWatchers).forEach(function (id) {
      if (pending[id]) return;
      practiceWatchers[id].close();
      delete practiceWatchers[id];
      delete state.practiceWatch[id];
    });
    Object.keys(pending).forEach(function (id) {
      if (state.practiceWatch[id]) return;
      state.practiceWatch[id] = "probing";
      fetch(api.getJob(id))
        .then(function (resp) { return resp.ok ? resp.json() : null; })
        .then(function (job) {
          if (!job || job.status === "error") {
            // probing -> gone is invisible (neither renders a pill or joins
            // the header count) — bookkeeping only, no repaint. Repainting
            // here made every dangling practice link rebuild the whole page
            // once per probe right after the first paint.
            state.practiceWatch[id] = "gone";
            return;
          }
          if (job.status === "done") {
            // Finished between refreshes — pull the lists so the row links.
            state.practiceWatch[id] = "done";
            loadSessions();
            return;
          }
          state.practiceWatch[id] = "analyzing";
          render();
          var watcher = window.vaJobEvents.watchJob(id, {
            onDone: function () {
              delete practiceWatchers[id];
              state.practiceWatch[id] = "done";
              refresh(); // both lists together, one repaint — the row links up
            },
            onError: function (info) {
              if (info.transient) return;
              delete practiceWatchers[id];
              if (info.exhausted) {
                // Lost the stream, but the job may still be running — let
                // the next refresh probe it again.
                delete state.practiceWatch[id];
              } else {
                state.practiceWatch[id] = "gone";
              }
              render();
            },
          });
          if (watcher) practiceWatchers[id] = watcher;
        })
        .catch(function (err) {
          console.warn("Home: probing practice job " + id + " failed; will retry.", err);
          // probing was invisible, so clearing it needs no repaint either.
          delete state.practiceWatch[id]; // network hiccup — retry next refresh
        });
    });
  }

  // Pin/flip this page's gender coding. The resolver's optimistic prefs write
  // notifies the subscription below, which repaints (and reverts on failure).
  function toggleGenderCoding() {
    var G = window.vaGenderPrefs;
    if (!G || state.genderCoding === null) return;
    G.setSurface("home", state.genderCoding ? "off" : "on").catch(function (err) {
      console.warn("Home gender-coding toggle failed; reverted.", err);
    });
  }

  function getMain() {
    var main = view.querySelector("main.va-home");
    if (!main) {
      while (view.firstChild) view.removeChild(view.firstChild);
      main = el("main", { class: "va-home max-w-[1180px] mx-auto px-6" });
      view.appendChild(main);
    }
    return main;
  }

  // A persistent, visually-hidden polite live region for the Recordings list.
  // It's a sibling of <main> (renderLayout tears down and rebuilds the list's
  // rows every refresh), so it survives the rebuild — a live region only
  // announces when its OWN text mutates while it stays in the DOM. The list
  // container itself carries no aria-live: row-by-row re-renders would flood a
  // screen reader. updateRecordingsStatus() sets this element's text.
  function ensureRecordingsStatus() {
    var status = view.querySelector("#recordings-status");
    if (!status) {
      status = el("p", { class: "sr-only", attrs: {
        id: "recordings-status",
        role: "status",
        "aria-live": "polite",
      } });
      view.appendChild(status);
    }
    return status;
  }

  // Announce the list's size + freshness after it re-renders. `count` is the
  // full library size (in-flight uploads + merged activity items). Pure string
  // shaping lives in vaHomeLogic.recordingsStatus (node-tested).
  function updateRecordingsStatus(count) {
    ensureRecordingsStatus().textContent =
      window.vaHomeLogic.recordingsStatus(count, new Date());
  }

  // A toolbar (sibling of <main>, so renderLayout's clear doesn't wipe it) that
  // hosts the Customize affordance.
  function ensureToolbar() {
    var bar = view.querySelector("#home-toolbar");
    if (!bar) {
      bar = el("div", { class: "hidden", attrs: { id: "home-toolbar" } });
      view.insertBefore(bar, getMain());
    }
    return bar;
  }

  // The layout to render: the saved Home layout (preferences.layout.home),
  // reconciled against the registry (stale/dup blocks dropped), or the default.
  function currentLayout() {
    var prefs = window.vaPrefs && window.vaPrefs.get();
    var saved = prefs && prefs.layout ? prefs.layout.home : null;
    return D.reconcile(saved, DEFAULT_HOME_LAYOUT);
  }

  // A single, minimal loading indicator — three muted dots that pulse via the
  // bundle's `breathe` keyframe. Deliberately NOT content-shaped: an earlier
  // per-block skeleton read as a finished page that then "reloaded" when the
  // real cards replaced it. This shows briefly in place of the page and is
  // swapped for the real content exactly once, when the data is ready. Inline
  // styles + tokens only, so it can't depend on a tree-shaken utility class.
  function loadingDot(delay) {
    return el("span", { attrs: { "aria-hidden": "true" }, style:
      "width:11px;height:11px;border-radius:999px;background:var(--fog);"
      + "display:inline-block;animation:breathe 1s ease-in-out " + delay + " infinite" });
  }
  function renderLoader(main) {
    while (main.firstChild) main.removeChild(main.firstChild);
    // Fill the viewport below the rail and centre the indicator both ways, so
    // it reads as a deliberate loading state — not a few stray dots up top.
    var failed = state.prefsError !== null;
    var children = [
      el("div", { style: "display:flex;gap:11px;align-items:center",
        children: [loadingDot("0s"), loadingDot(".16s"), loadingDot(".32s")] }),
      el("p", { style: "color:var(--fog-2);font-size:.72rem;letter-spacing:.14em;"
        + "text-transform:uppercase", text: failed ? "Preferences unavailable" : "Loading…" }),
    ];
    if (failed) {
      children.push(el("p", { style: "max-width:30rem;color:var(--fog-2);font-size:.86rem",
        text: state.prefsError }));
      children.push(el("button", {
        class: "btn-ghost rounded-lg px-4 h-10 text-sm",
        attrs: { type: "button" },
        text: "Reload and try again",
        on: { click: function () { window.location.reload(); } },
      }));
    }
    main.appendChild(el("div", {
      attrs: { role: failed ? "alert" : "status", "aria-label": failed
        ? "Preferences unavailable" : "Loading your progress" },
      style: "min-height:calc(100vh - 8rem);display:flex;flex-direction:column;gap:16px;"
        + "align-items:center;justify-content:center;text-align:center",
      children: children,
    }));
  }

  function render() {
    // Suppressed during a warm-revisit refresh() so the per-fetch renders don't
    // each rebuild the DOM (see refresh()).
    if (state.suppressRender) return;
    var main = getMain();
    renderToolbar(ensureToolbar());
    if (state.editing) { renderEditing(main); return; }
    // Hold the loader until the first load settles (state.ready), then content.
    if (!state.ready) { renderLoader(main); return; }
    D.renderLayout(main, currentLayout(), ctx());
    state.paintedResonanceUnit = state.resonanceUnit;
    // The entrance animation (.reveal rise, LED sweep) belongs to the FIRST
    // content paint only — the stylesheet suppresses it once the view is
    // marked settled, so later repaints swap the DOM in place instead of
    // fading the whole page back in (which read as a reload). The mark waits
    // out the animation itself (0.6s reveal; the LED sweep's staggered
    // transitions run ~0.9s) — flipping the class early would cancel it.
    if (!view.classList.contains("settled")) {
      setTimeout(function () { view.classList.add("settled"); }, 1000);
    }
  }

  // True when the surface already shows real content (not the loader / empty).
  function homeHasContent() {
    var main = view.querySelector("main.va-home");
    return !!(main && main.children.length && !main.querySelector('[role="status"]'));
  }

  // Surgically update one in-flight upload row's progress bar + label in place.
  // An SSE progress frame arrives several times/sec per upload and only moves
  // this row's bar and text — a full render() would tear down and rebuild the
  // whole surface (hero, LED meters, the trend SVG, the recordings list) on
  // every tick. Returns false (so the caller falls back to a full render) when
  // the row isn't on screen: the surface hasn't painted yet, it's in Customize
  // mode, another view is up, or the entry has flipped to an error card (which
  // renders no bar and must go through render()). Matches the id by attribute
  // scan rather than a CSS selector so an odd job id can't break the query.
  function patchInflightRow(id) {
    var main = view.querySelector("main.va-home");
    if (!main) return false;
    var entry = state.inflight.get(id);
    if (!entry || entry.status === "error") return false;
    var rows = main.querySelectorAll("[data-inflight]");
    var row = null;
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-inflight") === String(id)) { row = rows[i]; break; }
    }
    if (!row) return false;
    var bar = row.querySelector("[data-inflight-bar]");
    var text = row.querySelector("[data-inflight-progress]");
    if (!bar || !text) return false;
    bar.style.width = (entry.percent || 8) + "%";
    text.textContent = entry.progress || "queued";
    return true;
  }

  // A cheap signature of the fetch-derived state refresh() can change, so a warm
  // revisit can skip repainting when the background fetches returned nothing new.
  // Transient view-state (deleteError, showAllActivity, progressView) is excluded
  // on purpose — it changes only via user actions that already render(), and
  // activate() forces a repaint when a per-visit reset clears one of them.
  function dataSig() {
    return [
      state.sessions.length,
      (state.sessions[0] || {}).id,
      state.practiceRecords.length,
      state.genderCoding,
      state.inflight.size,
      JSON.stringify(state.practiceWatch),
      JSON.stringify(state.targets),
      JSON.stringify(state.similarityTrajectory),
    ].join("|");
  }

  // Quiet background refresh for a warm revisit: the content from the last visit
  // stays on screen, the per-fetch render() calls are suppressed, and we repaint
  // exactly once — and only if the data actually changed. Without this a revisit
  // fired four renders (cache + one per fetch, each resolving a frame apart), so
  // rAF can't coalesce them — they rebuilt the DOM (and the trend chart) four
  // times: the flicker the user saw as "loading twice" on every return to Home.
  function refresh() {
    var before = dataSig();
    var refreshEpoch = ++state.refreshEpoch;
    state.suppressRender = true;
    return Promise.allSettled([loadSessions(), loadPractice(), loadDisplayConfig()]).then(function () {
      if (refreshEpoch !== state.refreshEpoch) return;
      state.suppressRender = false;
      if (dataSig() !== before) render();
      probePendingAnalyses();
    });
  }

  // ── Customize edit mode (descriptor reducers + catalog-validated PATCH) ─────
  // Fallback mirrors ui_catalog.py's home max_blocks (keep in sync) for when the
  // catalog hasn't loaded; the server stays the validation authority on save.
  function homeCap() { return (state.catalog && state.catalog.max_blocks) || 10; }

  function blockLabel(type) {
    var types = (state.catalog && state.catalog.block_types) || [];
    var bt = types.filter(function (t) { return t.type === type; })[0];
    return (bt && bt.label) || type.replace(/_/g, " ");
  }

  function renderToolbar(bar) {
    while (bar.firstChild) bar.removeChild(bar.firstChild);
    syncHeaderCustomize();
    if (!state.editing) {
      bar.appendChild(el("button", { class: "mini-toggle", text: "Customize",
        attrs: { type: "button", title: "Rearrange, hide, add or swap panels" }, on: { click: enterEdit } }));
      return;
    }
    var empty = state.draftLayout.length === 0;
    bar.appendChild(el("span", { class: "text-xs text-fog2 mr-auto", attrs: { id: "editHint" },
      text: empty
        ? "Home needs at least one panel — add one or Reset for the defaults."
        : state.draftLayout.length + " / " + homeCap() + " blocks · drag the handle to reorder" }));
    bar.appendChild(el("button", { class: "mini-toggle", text: "Reset", attrs: { type: "button" }, on: { click: resetDraft } }));
    bar.appendChild(el("button", { class: "btn-ghost rounded-lg px-3 h-9 text-xs", text: "Cancel", attrs: { type: "button" }, on: { click: cancelEdit } }));
    var done = el("button", { class: "btn-amber rounded-lg px-3 h-9 text-xs", text: "Done", attrs: { type: "button" }, on: { click: saveLayout } });
    done.disabled = empty; // an empty save would silently restore defaults (reconcile fallback)
    bar.appendChild(done);
  }

  function syncHeaderCustomize() {
    var btn = document.getElementById("header-customize-btn");
    var label = document.getElementById("header-customize-label");
    if (!btn || !label) return;
    if (!isHomeActive()) return;
    label.textContent = state.editing ? "Done" : "Customize";
    btn.classList.toggle("btn-amber", state.editing);
    btn.classList.toggle("btn-ghost", !state.editing);
  }

  function ensureCatalog() {
    if (state.catalog) return Promise.resolve(state.catalog);
    return fetch(api.uiCatalog())
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        var surfaces = (data && data.surfaces) || [];
        state.catalog = surfaces.filter(function (s) { return s.surface === "home"; })[0] || null;
        return state.catalog;
      })
      .catch(function (err) { console.warn("Customize: catalog load failed", err); return null; });
  }

  function enterEdit() {
    if (state.editing) return; // re-entrancy guard (the catalog fetch is async)
    ensureCatalog().then(function () {
      if (!isHomeActive() || state.editing) return; // navigated away while loading
      state.editing = true;
      state.draftLayout = currentLayout(); // reconcile already returns clones
      if (typeof document !== "undefined") document.body.classList.add("editing");
      render();
    });
  }

  function cancelEdit() {
    state.editing = false;
    state.draftLayout = null;
    if (typeof document !== "undefined") document.body.classList.remove("editing");
    render();
  }

  var headerCustomize = document.getElementById("header-customize-btn");
  if (headerCustomize) {
    headerCustomize.addEventListener("click", function () {
      if (!isHomeActive()) return;
      if (state.editing) saveLayout();
      else enterEdit();
    });
  }

  function resetDraft() {
    state.draftLayout = cloneLayout(DEFAULT_HOME_LAYOUT);
    render();
  }

  function saveLayout() {
    var P = window.vaPrefs;
    if (!P || !P.patch) { cancelEdit(); return; }
    // An empty layout would be a legal PATCH but reconcile() treats "no saved
    // blocks" as "use the default", so saving nothing silently restores the
    // defaults. Refuse it (Done is also disabled in this state).
    if (!state.draftLayout.length) return;
    var layout = state.draftLayout.map(function (b) {
      var out = { id: b.id, type: b.type };
      if (b.fields && b.fields.length) out.fields = b.fields.slice();
      return out;
    });
    P.patch({ layout: { home: layout } }).then(function () {
      state.editing = false;
      state.draftLayout = null;
      // A freshly saved chart field should win over the transient toggle view.
      state.progressView.field = null;
      if (typeof document !== "undefined") document.body.classList.remove("editing");
      render();
    }).catch(function (err) {
      console.warn("Customize: layout save failed", err);
      var hint = view.querySelector("#editHint");
      if (hint) {
        hint.textContent = "Couldn't save layout — "
          + ((err && err.body && (err.body.message || err.body.error)) || "try again") + ".";
      }
    });
  }

  // ── edit render: one draggable wrapper per draft block + an add menu ────────
  function renderEditing(main) {
    while (main.firstChild) main.removeChild(main.firstChild);
    state.draftLayout.forEach(function (block) { main.appendChild(editBlock(block)); });
    addOptions().forEach(function (opt) {
      main.appendChild(el("button", { class: "add-block", text: "+ Add " + opt.label, attrs: { type: "button" },
        on: { click: function () { addBlockOption(opt); } } }));
    });
    if (state.draftLayout.length >= homeCap()) {
      main.appendChild(el("p", { class: "text-xs text-fog2 text-center py-2", text: "Block limit reached (" + homeCap() + ")." }));
    }
  }

  function editBlock(block) {
    var renderFn = D.getRenderer(block.type);
    var content = (renderFn ? renderFn(block, ctx()) : null) || emptyPlaceholder(block);
    // The block content is a live preview while editing — make it inert so a
    // mis-click (e.g. "Open in Studio") can't navigate away and silently drop
    // the unsaved draft. Only the edit tools (handle / hide / field) stay live.
    content.style.pointerEvents = "none";
    var handle = el("span", { class: "th", text: "⠿", attrs: { title: "Drag to reorder", draggable: "true", "aria-label": "Reorder " + blockLabel(block.type) },
      on: { dragstart: function (e) { onDragStart(e, block.id); }, dragend: onDragEnd } });
    var hideBtn = el("button", { class: "hx", text: "×", attrs: { type: "button", title: "Hide", "aria-label": "Hide " + blockLabel(block.type) },
      on: { click: function () { hideBlock(block.id); } } });
    var children = [el("div", { class: "blk-tools", children: [handle, hideBtn] }), fieldSwapper(block), content];
    return el("div", {
      class: "edit-block relative", attrs: { "data-block-id": block.id },
      on: { dragover: function (e) { e.preventDefault(); }, drop: function (e) { onDrop(e, block.id); } },
      children: children,
    });
  }

  function emptyPlaceholder(block) {
    return el("section", { class: "reveal rule pt-7 pb-7", attrs: { "data-block": block.type },
      children: [el("p", { class: "set-help", text: blockLabel(block.type) + " — appears here once it has data." })] });
  }

  // The two single-field blocks (progress_chart, metric_channel) get a field
  // selector — decision #6's "swap which field sits in a slot". The multi-field
  // standing strip keeps its default channels; the rest have no swappable field.
  function fieldSwapper(block) {
    if (block.type !== "progress_chart" && block.type !== "metric_channel") return null;
    var current = (block.fields && block.fields[0]) || "f0";
    var sel = el("select", { class: "sel text-xs", attrs: { "aria-label": "Field for " + blockLabel(block.type) },
      on: { change: function (e) { setBlockField(block.id, e.target.value); } },
      children: CHANNELS.map(function (c) { return el("option", { text: c.label, attrs: { value: c.key } }); }) });
    sel.value = current;
    return el("div", { class: "flex items-center gap-2 pt-3", children: [el("span", { class: "text-xs text-fog2", text: "Field" }), sel] });
  }

  // metric_channel is the only block addable more than once; every default block
  // is offered once (re-show) when it isn't currently present. The set logic +
  // cap live in the tested descriptors.addableBlocks; here we only attach labels.
  function addOptions() {
    var offerable = [{ type: "metric_channel", repeatable: true, fields: ["f0"], label: "metric channel" }];
    DEFAULT_HOME_LAYOUT.forEach(function (b) {
      if (b.type !== "metric_channel") {
        offerable.push({ type: b.type, repeatable: false, fields: b.fields ? b.fields.slice() : [], label: blockLabel(b.type) });
      }
    });
    return D.addableBlocks(state.draftLayout, offerable, homeCap());
  }

  function addBlockOption(opt) {
    // metric_channel repeats, so it needs a generated id ('mc-1', 'mc-2', …);
    // every other block reuses its fixed default id (it can only appear once).
    var id;
    if (opt.type === "metric_channel") {
      id = D.nextUniqueId(state.draftLayout, "mc");
    } else {
      var def = DEFAULT_HOME_LAYOUT.filter(function (b) { return b.type === opt.type; })[0];
      id = def ? def.id : opt.type;
    }
    state.draftLayout = D.addBlock(state.draftLayout, { id: id, type: opt.type, fields: opt.fields });
    render();
  }

  function hideBlock(id) { state.draftLayout = D.hide(state.draftLayout, id); render(); }
  function setBlockField(id, field) { state.draftLayout = D.setFields(state.draftLayout, id, [field]); render(); }

  var dragId = null;
  function onDragStart(e, id) {
    dragId = id;
    if (e.dataTransfer) { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", id); }
  }
  function onDragEnd() { dragId = null; }
  function onDrop(e, targetId) {
    e.preventDefault();
    var sourceId = dragId || (e.dataTransfer && e.dataTransfer.getData("text/plain"));
    if (!sourceId || sourceId === targetId) return;
    var toIndex = D.indexOfId(state.draftLayout, targetId);
    if (toIndex === -1) return;
    state.draftLayout = D.move(state.draftLayout, sourceId, toIndex);
    dragId = null;
    render();
  }

  // ── data ──────────────────────────────────────────────────────────────────
  // GET-as-JSON through the shared deduper (vaDedupFetch): this surface's
  // refreshes and the Studio rail's land on the same URLs in the same tick
  // (boot, job done, delete), so they must share one request each.
  function getJson(url) {
    if (window.vaDedupFetch) return window.vaDedupFetch.json(url);
    return fetch(url).then(function (resp) {
      if (!resp.ok) throw new Error("GET " + url + " failed (" + resp.status + ")");
      return resp.json();
    });
  }

  function loadSessions() {
    var requestEpoch = ++state.sessionLoadEpoch;
    // Similarity is an optional enrichment. Start it with the core request but
    // never make the session library's first paint or refresh wait for it.
    getJson(api.similarityTrajectory()).then(function (trajectory) {
      if (requestEpoch !== state.sessionLoadEpoch) return;
      var M = window.vaHomeMath;
      // Repaint only when the chart's input actually changed: the common case
      // (similarity extra not installed -> an empty payload replacing an
      // empty payload) would otherwise rebuild the whole Home layout on
      // every cold visit for nothing.
      var hadSeries = M.similaritySeries(state.similarityTrajectory).length >= 2;
      state.similarityTrajectory = trajectory;
      if (hadSeries || M.similaritySeries(trajectory).length >= 2) render();
    }).catch(function (err) {
      console.warn("Home: failed to load similarity trajectory", err);
    });
    return getJson(api.listSessions()).then(function (payload) {
      if (requestEpoch !== state.sessionLoadEpoch) return;
      state.sessions = payload.items || [];
      state.targets = payload.targets || {};
    }).catch(function (err) {
      console.warn("Home: failed to load sessions", err);
    }).then(function () {
      if (requestEpoch !== state.sessionLoadEpoch) return;
      state.loaded = true;
      render();
    });
  }

  // ── multi-file upload + background queue + live refresh ────────────────────
  function uploadFiles(files) {
    var list = Array.prototype.slice.call(files);
    list.forEach(function (file) {
      var ext = (file.name.split(".").pop() || "").toLowerCase();
      if (["wav", "mp3", "aiff", "aif"].indexOf(ext) === -1) return;
      var tempId = "pending-" + file.name + "-" + file.size;
      state.inflight.set(tempId, { filename: file.name, status: "queued", progress: "uploading", percent: 4 });
      render();

      var form = new FormData();
      form.append("file", file);
      fetch(api.uploadAnalysis(), { method: "POST", body: form })
        .then(function (resp) {
          return resp.json().then(function (data) {
            if (!resp.ok || !data.job_id) throw new Error((data && (data.message || data.error)) || "upload failed");
            state.inflight.delete(tempId);
            state.inflight.set(data.job_id, { filename: file.name, status: "analyzing", progress: "analyzing", percent: 10 });
            render();
            subscribeJob(data.job_id, file.name);
          });
        })
        .catch(function (err) {
          var entry = state.inflight.get(tempId) || { filename: file.name };
          entry.status = "error";
          entry.message = err.message;
          state.inflight.set(tempId, entry);
          render();
        });
    });
  }

  // Follow an upload's analysis through the shared watcher (vaJobEvents):
  // parse-guarded progress frames + capped native reconnects live there.
  function subscribeJob(jobId, filename) {
    window.vaJobEvents.watchJob(jobId, {
      onProgress: function (data) {
        var entry = state.inflight.get(jobId);
        if (!entry) return;
        if (data && data.progress) entry.progress = data.progress;
        entry.percent = Math.min(95, (entry.percent || 10) + 12);
        state.inflight.set(jobId, entry);
        // Patch only this row; full render() is the fallback when it isn't on
        // screen (see patchInflightRow). Stops the whole surface rebuilding
        // several times/sec per upload — the M8 SSE-progress hot path.
        if (!patchInflightRow(jobId)) render();
      },
      onDone: function () {
        state.inflight.delete(jobId);
        // Live-refresh: the finished job now appears as a Ready recording.
        loadSessions();
      },
      onError: function (info) {
        if (info.transient) return; // native retry in flight (watcher caps it)
        var entry = state.inflight.get(jobId) || { filename: filename };
        entry.status = "error";
        entry.message = info.exhausted
          ? "Lost connection to the analyzer — reload to retry."
          : info.message || "Analysis failed";
        state.inflight.set(jobId, entry);
        render();
      },
    });
  }

  // ── activation ─────────────────────────────────────────────────────────────
  function activate() {
    var P = window.vaPrefs;
    syncHomePrefs(P && P.get ? P.get() : null);
    // Capture whether either per-visit reset actually clears something the DOM
    // is still showing: the warm path below skips the per-fetch repaint, so a
    // reset that changed the view (but not the fetched data) must force one — or
    // a stale banner / expanded list would survive the revisit.
    var resetChanged = state.deleteError !== null || state.showAllActivity
      || Object.keys(state.expandedClusters).length > 0;
    state.deleteError = null; // a stale failure banner shouldn't outlive the visit
    state.showAllActivity = false; // each visit opens with the capped stream
    state.expandedClusters = {}; // each visit opens with sessions collapsed
    if (state.ready) {
      // Warm revisit: last visit's content is still in the DOM, so leave it on
      // screen (repaint only if it's missing/stale, or a reset above just
      // cleared something visible), then refresh quietly and repaint once — and
      // only if the data actually changed. This is what stops the
      // return-to-Home flicker.
      if (!homeHasContent() || resetChanged
          || state.paintedResonanceUnit !== state.resonanceUnit) render();
      refresh();
      return;
    }
    // First visit: hold the loader until prefs (the saved layout + display
    // unit) settle, then paint the real content exactly once. Other boot
    // requests share a safety timeout. Preferences remain a hard gate: a
    // failed/wedged read shows a recoverable error rather than guessing the
    // saved unit/layout and flashing different content later.
    state.prefsError = null; // a fresh activation is a fresh retry, not a dead end
    render(); // loader
    var coldEpoch = ++state.coldLoadEpoch;
    var revealed = false;
    function reveal() {
      if (revealed) return;
      revealed = true;
      state.ready = true;
      if (isHomeActive()) render();
      probePendingAnalyses();
    }
    var prefs = P && P.load
      ? P.load().then(function (loaded) {
          if (coldEpoch !== state.coldLoadEpoch) return;
          syncHomePrefs(loaded);
        })
      : Promise.resolve();
    var bootFetches = Promise.allSettled([
      loadSessions(), loadPractice(), loadDisplayConfig(),
    ]);
    var bootReady = Promise.race([
      bootFetches,
      new Promise(function (resolve) { setTimeout(resolve, 4000); }),
    ]);
    var prefsTimer = setTimeout(function () {
      if (coldEpoch !== state.coldLoadEpoch || state.ready) return;
      state.prefsError = PREFS_UNAVAILABLE_COPY;
      if (isHomeActive()) render();
    }, 10000);
    // Two-arm then: the rejection arm handles ONLY the prefs read failing. A
    // trailing .catch also swallowed throws from reveal()/render() and
    // re-rendered them as a prefs error — hiding the real failure behind a
    // second doomed paint.
    prefs.then(
      function () {
        if (coldEpoch !== state.coldLoadEpoch) return;
        clearTimeout(prefsTimer);
        state.prefsError = null;
        return bootReady.then(reveal);
      },
      function () {
        if (coldEpoch !== state.coldLoadEpoch) return;
        clearTimeout(prefsTimer);
        state.prefsError = PREFS_UNAVAILABLE_COPY;
        if (isHomeActive()) render();
      }
    );
  }

  function isHomeActive() {
    var hash = (window.location.hash || "").replace(/^#/, "");
    return hash === "" || hash === "home";
  }

  window.addEventListener("hashchange", function () {
    if (isHomeActive()) activate();
    else if (state.editing) cancelEdit(); // leaving Home exits Customize cleanly
  });
  if (isHomeActive()) activate();

  // Re-render when the saved layout (or other prefs) change — e.g. after the
  // user saves a Customize edit, Settings updates targets, or gender coding
  // flips (here, in Settings, or on another surface). vaGenderPrefs.subscribe
  // piggybacks on vaPrefs notifications and adds global-config changes.
  function onPrefsChange() {
    var P = window.vaPrefs;
    syncHomePrefs(P && P.get ? P.get() : null);
    if (window.vaGenderPrefs) state.genderCoding = window.vaGenderPrefs.effective("home");
    if (isHomeActive()) render();
  }
  if (window.vaGenderPrefs && window.vaGenderPrefs.subscribe) {
    window.vaGenderPrefs.subscribe(onPrefsChange);
  } else if (window.vaPrefs && window.vaPrefs.subscribe) {
    window.vaPrefs.subscribe(onPrefsChange);
  }

  // reload() is the coalesced refresh(): BOTH lists reload together (a
  // practice row's linked/analyzing state derives from sessions AND practice
  // records, so half-fresh inputs painted the stale "no Open in Studio"
  // card), the per-fetch renders are suppressed, and the surface repaints at
  // most once — only when the data signature actually changed.
  window.VocalAnalyzerHome = {
    activate: activate,
    reload: refresh,
  };

  // Test hook (same pattern as practice.js' _practiceTestHooks): lets the
  // jsdom harness seed in-flight uploads and drive the SSE-progress row patch
  // without a live upload. Not part of the surface's public contract.
  window._homeTestHooks = {
    state: state,
    render: render,
    patchInflightRow: patchInflightRow,
  };
})();
