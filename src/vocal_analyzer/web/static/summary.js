/**
 * Summary cards: gauges, spectrum bars, radar chart, and insights.
 *
 * Generates inline SVG matching the HTML report's visual style.
 */

const COLORS = {
  masculine: '#4A90D9',
  androgynous: '#E6C04A',
  feminine: '#D94A8C',
};

const BG_DARK = '#0F1117';
const BORDER_SUBTLE = '#2A2E3D';
const TEXT_DIM = '#555B6E';
const TEXT_SECONDARY = '#8B8FA3';

/** Classify a value against a range. */
function classify(value, range) {
  if (value >= range.feminine.low && value <= range.feminine.high) return 'feminine';
  if (value >= range.androgynous.low && value <= range.androgynous.high) return 'androgynous';
  if (value >= range.masculine.low && value <= range.masculine.high) return 'masculine';
  // Closest
  if (value < range.masculine.low) return 'masculine';
  if (value > range.feminine.high) return 'feminine';
  return 'androgynous';
}

/** Compute position 0-1 across the full range. */
function rangePosition(value, range) {
  const low = range.masculine.low;
  const high = range.feminine.high;
  if (high === low) return 0.5;
  return Math.max(0, Math.min(1, (value - low) / (high - low)));
}

/** Render a spectrum bar SVG. */
function renderSpectrumBar(label, value, unit, range) {
  const w = 320, h = 24;
  const fullLow = range.masculine.low;
  const fullHigh = range.feminine.high;
  const fullSpan = fullHigh - fullLow;
  if (fullSpan === 0) return '';

  const zones = [
    { zone: range.masculine, color: COLORS.masculine },
    { zone: range.androgynous, color: COLORS.androgynous },
    { zone: range.feminine, color: COLORS.feminine },
  ];

  let rects = '';
  for (const { zone, color } of zones) {
    const x1 = (zone.low - fullLow) / fullSpan * w;
    const x2 = (zone.high - fullLow) / fullSpan * w;
    rects += `<rect x="${x1}" y="${h/2-4}" width="${x2-x1}" height="8" rx="4" fill="${color}" opacity="0.7"/>`;
  }

  const pos = rangePosition(value, range);
  const mx = Math.max(6, Math.min(w - 6, pos * w));
  const ds = 6;
  const diamond = `<polygon points="${mx},${h/2-ds} ${mx+ds},${h/2} ${mx},${h/2+ds} ${mx-ds},${h/2}"
    fill="white" stroke="${BG_DARK}" stroke-width="1"/>`;

  return `
    <div class="spectrum-row">
      <span class="spectrum-label">${label}</span>
      <div class="spectrum-bar-wrap">
        <svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px" preserveAspectRatio="xMidYMid meet">
          ${rects}${diamond}
        </svg>
      </div>
    </div>`;
}

/** Render a radar chart SVG. */
function renderRadar(metrics, size) {
  size = size || 280;
  const cx = size / 2, cy = size / 2;
  const rMax = size / 2 - 35;
  const n = metrics.length;
  if (n === 0) return '';

  const angleStep = 2 * Math.PI / n;
  const pt = (i, r) => {
    const a = -Math.PI / 2 + i * angleStep;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };

  // Grid
  let grid = '';
  for (const frac of [0.25, 0.5, 0.75, 1.0]) {
    const pts = Array.from({length: n}, (_, i) => pt(i, frac * rMax).join(',')).join(' ');
    grid += `<polygon points="${pts}" fill="none" stroke="${BORDER_SUBTLE}" stroke-width="0.5"/>`;
  }
  for (let i = 0; i < n; i++) {
    const [x, y] = pt(i, rMax);
    grid += `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="${BORDER_SUBTLE}" stroke-width="0.5"/>`;
  }

  // Data polygon
  const dataPts = metrics.map((m, i) => pt(i, m.pos * rMax).join(',')).join(' ');
  const polygon = `<polygon points="${dataPts}" fill="${COLORS.androgynous}" fill-opacity="0.12"
    stroke="${COLORS.androgynous}" stroke-width="1.5"/>`;

  // Dots and labels
  let dots = '', labels = '';
  for (let i = 0; i < n; i++) {
    const m = metrics[i];
    const [px, py] = pt(i, m.pos * rMax);
    const color = COLORS[m.cls];
    dots += `<circle cx="${px}" cy="${py}" r="4" fill="${color}" stroke="${BG_DARK}" stroke-width="1.5"/>`;

    const [lx, ly] = pt(i, rMax + 16);
    let anchor = 'middle';
    if (lx < cx - 10) anchor = 'end';
    else if (lx > cx + 10) anchor = 'start';
    labels += `<text x="${lx}" y="${ly}" text-anchor="${anchor}" font-size="9"
      fill="${TEXT_SECONDARY}" font-family="Menlo,Consolas,monospace">${m.label}</text>`;
  }

  return `<svg viewBox="0 0 ${size} ${size}" width="100%" style="max-width:${size}px">
    ${grid}${polygon}${dots}${labels}</svg>`;
}

let _tileTooltipCounter = 0;

/** Render the secondary-metrics tile grid into a container.
 *
 * Each `MetricDisplay` from the metric registry becomes one tile with the
 * label, formatted value, and an info icon that reveals a tooltip on hover
 * or focus. The tooltip uses ``aria-describedby`` so screen readers can
 * announce the description text the same way sighted users see it.
 */
function renderTileGrid(container, metrics) {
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

    container.appendChild(tile);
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
function buildSummary(result) {
  const ranges = result.ranges || {};
  const metrics = result.metrics || [];

  const metricsByKey = {};
  for (const metric of metrics) {
    if (metric && metric.key) {
      metricsByKey[metric.key] = metric;
    }
  }

  const bars = [];
  const radarMetrics = [];

  for (const target of PRIMARY_METRIC_TARGETS) {
    const metric = metricsByKey[target.metricKey];
    const range = ranges[target.rangeKey];
    if (!metric || !range) continue;
    const value = metric.value;
    if (value === null || value === undefined) continue;
    bars.push(renderSpectrumBar(target.cardLabel, value, metric.unit || 'Hz', range));
    radarMetrics.push({
      label: target.radarLabel,
      pos: rangePosition(value, range),
      cls: metric.classification,
    });
  }

  document.getElementById('spectrum-bars').innerHTML = bars.join('');
  document.getElementById('radar-container').innerHTML = renderRadar(radarMetrics);
  renderTileGrid(document.getElementById('secondary-metrics'), metrics);
}

window.buildSummary = buildSummary;
