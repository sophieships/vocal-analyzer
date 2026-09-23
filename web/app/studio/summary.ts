import {application} from '../application/bootstrap';
import type {AnalysisReport, DocsLinks} from '../application/generated';
import type {Metric, SpectrumRange, EvidenceStatus, StudioReport} from './types';
/**
 * Summary cards: spectrum bars, secondary metric tile grid, and detail list.
 *
 * Drives every dashboard surface from the canonical metric registry payload
 * (`result.metrics`) so the dashboard cannot drift from the HTML / Markdown
 * report values.
 */

const COLORS = {
  masculine: '#4A90D9',
  androgynous: '#E6C04A',
  feminine: '#D94A8C',
};

const BG_DARK = '#0F1117';
const SVG_NS = 'http://www.w3.org/2000/svg';

/** Compute position 0-1 across the full range. */
function rangePosition(value: number, range: SpectrumRange) {
  const low = range.masculine.low;
  const high = range.feminine.high;
  if (high === low) return 0.5;
  return Math.max(0, Math.min(1, (value - low) / (high - low)));
}

/** Build a spectrum bar as a DOM node.
 *
 * Pre-#52 this returned an HTML string interpolated via template
 * literals and was concatenated with `bars.join('')` then assigned via
 * innerHTML. Today's labels come from constants in
 * PRIMARY_METRIC_TARGETS and are safe, but a future caller passing a
 * server-derived label or unit would have been an XSS vector. Building
 * the DOM nodes directly removes that future risk and makes the SVG
 * structure easier to read than escaped string templates.
 */
function buildSpectrumBar(label: string, value: number, unit: string, range: SpectrumRange) {
  const w = 320, h = 24;
  const fullLow = range.masculine.low;
  const fullHigh = range.feminine.high;
  const fullSpan = fullHigh - fullLow;
  if (fullSpan === 0) return null;

  const row = document.createElement('div');
  row.className = 'spectrum-row';

  const labelEl = document.createElement('span');
  labelEl.className = 'spectrum-label';
  labelEl.textContent = label;
  row.appendChild(labelEl);

  const wrap = document.createElement('div');
  wrap.className = 'spectrum-bar-wrap';

  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.setAttribute('width', '100%');
  svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
  svg.style.maxWidth = `${w}px`;

  const zones = [
    { zone: range.masculine, color: COLORS.masculine },
    { zone: range.androgynous, color: COLORS.androgynous },
    { zone: range.feminine, color: COLORS.feminine },
  ];
  for (const { zone, color } of zones) {
    const x1 = (zone.low - fullLow) / fullSpan * w;
    const x2 = (zone.high - fullLow) / fullSpan * w;
    const rect = document.createElementNS(SVG_NS, 'rect');
    rect.setAttribute('x', String(x1));
    rect.setAttribute('y', String(h / 2 - 4));
    rect.setAttribute('width', String(x2 - x1));
    rect.setAttribute('height', '8');
    rect.setAttribute('rx', '4');
    rect.setAttribute('fill', color);
    rect.setAttribute('opacity', '0.7');
    svg.appendChild(rect);
  }

  const pos = rangePosition(value, range);
  const mx = Math.max(6, Math.min(w - 6, pos * w));
  const ds = 6;
  const diamond = document.createElementNS(SVG_NS, 'polygon');
  diamond.setAttribute(
    'points',
    `${mx},${h / 2 - ds} ${mx + ds},${h / 2} ${mx},${h / 2 + ds} ${mx - ds},${h / 2}`,
  );
  diamond.setAttribute('fill', 'white');
  diamond.setAttribute('stroke', BG_DARK);
  diamond.setAttribute('stroke-width', '1');
  svg.appendChild(diamond);

  wrap.appendChild(svg);
  row.appendChild(wrap);
  return row;
}

let _tileTooltipCounter = 0;

/** Render the secondary-metrics tile grid into a container.
 *
 * Each `MetricDisplay` from the metric registry becomes one tile with the
 * label, formatted value, and an info icon that reveals a tooltip on hover
 * or focus. The tooltip uses ``aria-describedby`` so screen readers can
 * announce the description text the same way sighted users see it.
 *
 * When a metric carries ``docsUrl`` the tile also gets a "Learn more →"
 * link; absent ``docsUrl`` the slot is omitted so the link is purely
 * additive and never required for the tile to render.
 */
function renderTileGrid(container: HTMLElement | null, metrics: Metric[] | undefined) {
  if (!container) return;
  container.replaceChildren();

  const secondary = (metrics || []).filter((m) => m && m.category === 'secondary');
  if (!secondary.length) {
    const empty = document.createElement('p');
    empty.className = 'tile-grid-empty';
    empty.textContent = 'No secondary metrics available for this recording.';
    container.appendChild(empty);
    return;
  }

  for (const metric of secondary) {
    const tile = document.createElement('div');
    tile.className = 'metric-tile';

    const label = document.createElement('div');
    label.className = 'metric-tile-label';
    label.textContent = metric.label;
    tile.appendChild(label);

    const value = document.createElement('div');
    value.className = 'metric-tile-value';
    value.textContent = metric.formatted_value || '';
    tile.appendChild(value);

    // Confidence chip. The metric registry omits ``confidence`` from
    // ``extras`` when a metric is at full ``high`` with no reasons, so an
    // absent chip reads as "no notable caveats" to the user.
    const extras = metric.extras || {};
    if (extras.confidence) {
      const chip = document.createElement('span');
      chip.className =
        'metric-tile-confidence '
        + `metric-tile-confidence-${extras.confidence}`;
      chip.textContent = extras.confidence;
      chip.setAttribute('aria-label', `Confidence: ${extras.confidence}`);
      tile.appendChild(chip);
    }

    if (extras.evidence_status && extras.evidence_status.label) {
      const status = extras.evidence_status;
      const tierSlug = String(status.tier || '').replace(/\s+/g, '-');
      const chip = document.createElement('span');
      chip.className =
        'metric-tile-evidence '
        + `metric-tile-evidence-${tierSlug}`;
      chip.textContent = status.label || "";
      chip.setAttribute('aria-label', `Evidence status: ${status.label}`);
      if (status.description) chip.title = status.description;
      tile.appendChild(chip);
    }

    if (metric.tooltip) {
      const tooltipId = `tile-tip-${++_tileTooltipCounter}`;

      const info = document.createElement('button');
      info.type = 'button';
      info.className = 'metric-tile-info';
      info.setAttribute('aria-describedby', tooltipId);
      info.setAttribute('aria-label', `${metric.label} info`);
      info.textContent = '\u24D8'; // ⓘ
      tile.appendChild(info);

      const tooltip = document.createElement('span');
      tooltip.id = tooltipId;
      tooltip.role = 'tooltip';
      tooltip.className = 'metric-tile-tooltip';
      tooltip.textContent = metric.tooltip;
      tile.appendChild(tooltip);
    }

    if (metric.docsUrl) {
      const learn = document.createElement('a');
      learn.className = 'metric-tile-docs-link';
      learn.href = metric.docsUrl;
      learn.textContent = 'Learn more \u2192';
      learn.setAttribute('aria-label', `Learn more about ${metric.label}`);
      tile.appendChild(learn);
    }

    // Method footer: only rendered when ``extras.method`` is set;
    // metrics without a user-visible method choice omit it entirely.
    if (extras.method) {
      const methodFooter = document.createElement('div');
      methodFooter.className = 'metric-tile-method';
      const methodLabel = String(extras.method).replace(/_/g, '-');
      methodFooter.textContent = `Method: ${methodLabel}`;
      tile.appendChild(methodFooter);
    }

    container.appendChild(tile);
  }
}

/** Render the analysis-level acoustic evidence status card. */
export function renderEvidenceStatus(container: HTMLElement | null, evidenceStatus: EvidenceStatus | undefined) {
  const card = document.getElementById('evidence-status-card');
  if (!container) return;
  container.replaceChildren();

  const metrics = evidenceStatus && Array.isArray(evidenceStatus.metrics)
    ? evidenceStatus.metrics
    : [];
  if (card) card.hidden = metrics.length === 0;
  if (!metrics.length) return;

  const boundary = document.createElement('p');
  boundary.className = 'evidence-boundary';
  boundary.textContent = evidenceStatus?.validation_boundary || '';
  container.appendChild(boundary);

  const list = document.createElement('dl');
  list.className = 'evidence-tier-list';
  const counts = evidenceStatus?.counts || {};
  const tierEntries = Object.entries(evidenceStatus?.tiers || {});
  for (const [tier, definition] of tierEntries) {
    const count = counts[tier] || 0;
    if (!count) continue;

    const term = document.createElement('dt');
    term.textContent = definition.label || tier;
    const def = document.createElement('dd');
    const noun = count === 1 ? 'metric' : 'metrics';
    def.textContent = `${count} ${noun} - ${definition.description || ''}`;
    list.append(term, def);
  }
  container.appendChild(list);
}

// These tags and attributes cover visualizations/vowel_charts.py's output.
const CHART_SVG_ATTRIBUTES: Record<string, readonly string[]> = {
  svg: ['xmlns', 'viewBox', 'width', 'style', 'aria-label'],
  line: ['x1', 'y1', 'x2', 'y2', 'stroke', 'stroke-width'],
  text: ['x', 'y', 'text-anchor', 'font-size', 'fill', 'font-family', 'transform',
    'paint-order', 'stroke', 'stroke-width', 'stroke-linejoin'],
  circle: ['cx', 'cy', 'r', 'fill', 'opacity'],
  rect: ['x', 'y', 'width', 'height', 'rx', 'fill', 'opacity'],
  title: [],
};
const SVG_NUMBER = '-?(?:\\d+(?:\\.\\d*)?|\\.\\d+)';
const CHART_SVG_VALUES: Record<string, RegExp> = {
  xmlns: /^http:\/\/www\.w3\.org\/2000\/svg$/,
  viewBox: new RegExp(`^${SVG_NUMBER} ${SVG_NUMBER} ${SVG_NUMBER} ${SVG_NUMBER}$`),
  width: new RegExp(`^(?:${SVG_NUMBER}|100%)$`),
  style: /^max-width:\s*\d+(?:\.\d+)?px;?$/,
  'aria-label': /^[^<>]*$/,
  fill: /^#[\da-f]{6}$/i,
  stroke: /^#[\da-f]{6}$/i,
  'text-anchor': /^(?:middle|end)$/,
  'font-family': /^Menlo,Consolas,monospace$/,
  transform: new RegExp(`^rotate\\(${SVG_NUMBER} ${SVG_NUMBER} ${SVG_NUMBER}\\)$`),
  'paint-order': /^stroke$/,
  'stroke-linejoin': /^round$/,
};
const CHART_SVG_NUMBER = new RegExp(`^${SVG_NUMBER}$`);

/** Parse and validate imported chart SVG before attaching it to the document. */
export function injectSvg(host: HTMLElement | null, svgString: string) {
  if (!host) return;
  host.replaceChildren();
  if (!svgString) return;
  // We deliberately log every reason injectSvg falls through to the text
  // fallback. The earlier &emsp;/missing-xmlns bugs were silent for
  // exactly this reason — DOMParser('image/svg+xml') doesn't throw on
  // malformed input, it returns a <parsererror> document, and the catch
  // arm here used to swallow real exceptions too. Keep the layout-safe
  // fallback, but make any future SVG-contract regression visible in
  // devtools instead of invisible in the rendered DOM.
  try {
    const parsed = new DOMParser().parseFromString(svgString, 'image/svg+xml');
    const parserError = parsed.querySelector('parsererror');
    if (parserError) {
      console.error(
        'vowel chart SVG failed to parse:',
        parserError.textContent,
        '\nSVG (first 200 chars):',
        svgString.slice(0, 200),
      );
    } else {
      const root = parsed.documentElement;
      if (root && root.localName === 'svg' && root.namespaceURI === SVG_NS) {
        if (parsed.doctype) throw new Error('Chart SVG must not contain a document type.');
        for (const element of [root, ...root.querySelectorAll('*')]) {
          const allowed = Object.hasOwn(CHART_SVG_ATTRIBUTES, element.localName)
            ? CHART_SVG_ATTRIBUTES[element.localName] : undefined;
          if (element.namespaceURI !== SVG_NS || !allowed) {
            throw new Error('Unsupported chart SVG element: ' + element.localName);
          }
          for (const child of element.childNodes) {
            if (child.nodeType !== element.ELEMENT_NODE && child.nodeType !== element.TEXT_NODE) {
              throw new Error('Unsupported chart SVG node.');
            }
          }
          for (const attribute of element.attributes) {
            const {name, value, namespaceURI} = attribute;
            const validNamespace = !namespaceURI ||
              (name === 'xmlns' && namespaceURI === 'http://www.w3.org/2000/xmlns/');
            const pattern = CHART_SVG_VALUES[name] || CHART_SVG_NUMBER;
            if (!validNamespace || !allowed.includes(name) || !pattern.test(value)) {
              throw new Error('Unsupported chart SVG attribute: ' + name);
            }
          }
        }
        host.appendChild(document.importNode(root, true));
        return;
      }
      console.error(
        'vowel chart SVG parsed without error but root is not <svg>:',
        root && root.nodeName,
        '\nSVG (first 200 chars):',
        svgString.slice(0, 200),
      );
    }
  } catch (err) {
    console.error(
      'vowel chart SVG injection threw:',
      err,
      '\nSVG (first 200 chars):',
      svgString.slice(0, 200),
    );
  }
  const fallback = document.createElement('p');
  fallback.className = 'vowel-chart-fallback';
  fallback.textContent = 'Chart unavailable for this recording.';
  host.appendChild(fallback);
}

/** Show or hide the vowel chart cards depending on whether the SVG exists. */
export function renderVowelCharts(result: AnalysisReport) {
  const spaceCard = document.getElementById('vowel-space-card');
  const spaceHost = document.getElementById('vowel-space-host');
  const barsCard = document.getElementById('vowel-bars-card');
  const barsHost = document.getElementById('vowel-bars-host');

  const spaceSvg = result.vowel_space_svg || '';
  const barsSvg = result.vowel_bars_svg || '';

  if (spaceCard) {
    spaceCard.hidden = !spaceSvg;
  }
  if (spaceSvg) {
    injectSvg(spaceHost, spaceSvg);
  } else if (spaceHost) {
    spaceHost.replaceChildren();
  }

  if (barsCard) {
    barsCard.hidden = !barsSvg;
  }
  if (barsSvg) {
    injectSvg(barsHost, barsSvg);
  } else if (barsHost) {
    barsHost.replaceChildren();
  }
}

/** Render the DETAIL category metrics into a definition list.
 *
 * The detail card replaces the old two-axis Voice Profile radar (which was
 * degenerate with only F0 and dispersion as axes) with a dense list of raw
 * frequency rows the analyzer already produces — F1/F2/F3 medians, formant
 * ceiling, voiced frame count, recording duration, sample rate.
 */
function renderDetailList(container: HTMLElement | null, metrics: Metric[] | undefined) {
  if (!container) return;
  container.replaceChildren();

  const detail = (metrics || []).filter((m) => m && m.category === 'detail');
  if (!detail.length) {
    const empty = document.createElement('p');
    empty.className = 'detail-list-empty';
    empty.textContent = 'No detailed measurements available for this recording.';
    container.appendChild(empty);
    return;
  }

  for (const metric of detail) {
    const term = document.createElement('dt');
    term.textContent = metric.label;
    if (metric.tooltip) {
      term.title = metric.tooltip;
    }

    const def = document.createElement('dd');
    def.textContent = metric.formatted_value || '';

    container.appendChild(term);
    container.appendChild(def);
  }
}

/**
 * Visual targets driven from the metric registry.
 *
 * Each entry maps a metric `key` (canonical id from the Python registry in
 * `summaries/metric_registry.py`) to its dashboard label and the
 * `result.ranges` lookup key. The metric registry is the single source of
 * truth — `cardLabel`/`radarLabel` are dashboard-side display affordances
 * and the registry's classification + numeric value flow through unchanged.
 */
const PRIMARY_METRIC_TARGETS = [
  {
    metricKey: 'f0',
    cardLabel: 'Pitch (F0)',
    radarLabel: 'Pitch',
    rangeKey: 'pitch',
  },
  {
    metricKey: 'formant_dispersion',
    cardLabel: 'Formant Dispersion',
    radarLabel: 'Dispersion',
    rangeKey: 'formant_dispersion',
  },
];

/** Build the full summary panel from API result.
 *
 * Spectrum bar / radar values are sourced from `result.metrics` (the
 * canonical metric registry array). Each PRIMARY metric is matched against
 * `PRIMARY_METRIC_TARGETS` by key. Reading sibling fields like
 * `analysis.pitch.mean` directly here would silently desynchronise the
 * dashboard value from every other surface — the registry contract is
 * what prevents that drift.
 */
export function buildSummary(input: AnalysisReport) {
  const result = input as StudioReport;
  const ranges = result.ranges || {};

  // The dashboard is fully driven by `result.metrics`. Empty array is a
  // valid "this recording produced no metrics" state, but a missing or
  // non-array `metrics` field means the backend payload doesn't match the
  // frontend contract. Throwing here lets studio/app.ts surface the message in
  // the dashboard cards instead of silently showing the per-category "no
  // data" placeholders that mask the real problem.
  //
  // Historically the most common cause was a stale dev server running
  // code from before the metric registry array (built from
  // `metric_displays` in api.py) was added to /api/v1/jobs/{id}. The thrown
  // message stays generic so it ages well past that specific incident
  // — anything that drops or renames the field hits the same path.
  if (!Array.isArray(result.metrics)) {
    throw new Error(
      "API response is missing the 'metrics' array — the analyzer " +
      "server is out of date or misconfigured. Restart it and refresh."
    );
  }
  const metrics = result.metrics;

  const metricsByKey: Record<string, Metric> = {};
  for (const metric of metrics) {
    if (metric && metric.key) {
      metricsByKey[metric.key] = metric;
    }
  }


  const barNodes = [];

  for (const target of PRIMARY_METRIC_TARGETS) {
    const metric = metricsByKey[target.metricKey];
    const range = ranges[target.rangeKey];
    if (!metric || !range) continue;
    const value = metric.value;
    if (value === null || value === undefined) continue;
    const bar = buildSpectrumBar(target.cardLabel, value, metric.unit || 'Hz', range);
    if (bar) barNodes.push(bar);
  }

  // Decorate the secondary tiles with their docs URLs when the
  // /api/v1/docs-links cache is populated. The ``typeof`` guard lets the
  // test harness extract buildSummary without stubbing cache globals;
  // if the boot-time fetch hasn't resolved yet, tiles render without
  // the "Learn more →" link and pick it up on the next analysis.
  if (typeof _docsLinksCache !== 'undefined' && _docsLinksCache) {
    applyDocsLinks(metrics, _docsLinksCache);
  }

  document.getElementById('spectrum-bars')?.replaceChildren(...barNodes);
  renderTileGrid(document.getElementById('secondary-metrics'), metrics);
  renderEvidenceStatus(
    document.getElementById('evidence-status'),
    result.evidence_status,
  );
  renderVowelCharts(result);
  renderDetailList(document.getElementById('detail-measurements'), metrics);
}

/**
 * In-memory cache of /api/v1/docs-links. Populated by ``_fetchDocsLinks``
 * (primed at boot from studio/app.ts) and reused for the lifetime of the page.
 * ``buildSummary`` only reads this cache. A single fetch per session is
 * plenty — the map is small and static per server boot.
 */
let _docsLinksCache: DocsLinks | null = null;
let _docsLinksInFlight: Promise<DocsLinks> | null = null;

export async function _fetchDocsLinks(): Promise<DocsLinks> {
  if (_docsLinksCache !== null) return _docsLinksCache;
  if (_docsLinksInFlight) return _docsLinksInFlight;
  _docsLinksInFlight = application.getDocsLinks()
    .catch((err) => {
      console.warn('/api/v1/docs-links fetch failed:', err);
      return {};
    })
    .then((map) => {
      _docsLinksCache = map || {};
      _docsLinksInFlight = null;
      return _docsLinksCache;
    });
  return _docsLinksInFlight;
}

/** Decorate registry metrics in place with their docs URLs.
 *
 * Mutates the metric objects so the existing renderTileGrid slot
 * picks them up without a signature change. Metrics without a
 * registry pointer (warnings, some legacy keys) simply carry no
 * docsUrl and the slot stays hidden.
 */
export function applyDocsLinks(metrics: Metric[] | undefined, docsLinks: DocsLinks | null) {
  if (!Array.isArray(metrics) || !docsLinks) return;
  for (const metric of metrics) {
    if (!metric || !metric.key) continue;
    const url = docsLinks[metric.key];
    if (url) metric.docsUrl = url;
  }
}

// Exposed so the redesigned Studio (studio.ts) can reuse the security-safe
// server-SVG vowel-chart injection without re-running the legacy buildSummary.
