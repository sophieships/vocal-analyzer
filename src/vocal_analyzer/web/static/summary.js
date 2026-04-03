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

/** Render a gauge card. */
function renderGauge(label, value, unit, range) {
  const cls = classify(value, range);
  const color = COLORS[cls];
  return `
    <div class="gauge-card">
      <h3>${label}</h3>
      <svg viewBox="0 0 120 75" width="120" style="display:block;margin:0 auto">
        ${_gaugeArc(60, 60, 45, range)}
        ${_gaugeNeedle(60, 60, 45, rangePosition(value, range))}
      </svg>
      <div class="gauge-value" style="color:${color}">${typeof value === 'number' ? value.toFixed(1) : value} ${unit}</div>
      <div class="gauge-class class-${cls}">${cls}</div>
    </div>`;
}

function _gaugeArc(cx, cy, r, range) {
  const zones = [
    { frac: [0, 0.333], color: COLORS.masculine },
    { frac: [0.333, 0.667], color: COLORS.androgynous },
    { frac: [0.667, 1], color: COLORS.feminine },
  ];
  let arcs = '';
  for (const z of zones) {
    const a1 = Math.PI + z.frac[0] * Math.PI;
    const a2 = Math.PI + z.frac[1] * Math.PI;
    const x1 = cx + r * Math.cos(a1), y1 = cy + r * Math.sin(a1);
    const x2 = cx + r * Math.cos(a2), y2 = cy + r * Math.sin(a2);
    arcs += `<path d="M${x1},${y1} A${r},${r} 0 0,1 ${x2},${y2}"
      stroke="${z.color}" stroke-width="6" fill="none" opacity="0.7"/>`;
  }
  return arcs;
}

function _gaugeNeedle(cx, cy, r, pos) {
  const angle = Math.PI + pos * Math.PI;
  const nx = cx + (r - 10) * Math.cos(angle);
  const ny = cy + (r - 10) * Math.sin(angle);
  return `<line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}"
    stroke="white" stroke-width="2" stroke-linecap="round"/>
    <circle cx="${cx}" cy="${cy}" r="3" fill="white"/>`;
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

/** Render insight cards without trusting API strings as HTML. */
function renderInsights(container, insights) {
  container.replaceChildren();

  if (!insights || !insights.length) {
    const empty = document.createElement('p');
    empty.style.color = 'var(--text-dim)';
    empty.textContent = 'No insights available.';
    container.appendChild(empty);
    return;
  }

  for (const insight of insights) {
    const card = document.createElement('div');
    card.className = 'insight-card';

    const metric = document.createElement('div');
    metric.className = 'insight-metric';
    metric.textContent = `${insight.metric_name} `;

    const classification = document.createElement('span');
    classification.className = `class-${insight.classification}`;
    classification.textContent = insight.classification;
    metric.appendChild(classification);

    const explanation = document.createElement('div');
    explanation.className = 'insight-explanation';
    explanation.textContent = insight.explanation;

    card.appendChild(metric);
    card.appendChild(explanation);

    if (insight.suggestion) {
      const suggestion = document.createElement('div');
      suggestion.className = 'insight-suggestion';
      suggestion.textContent = insight.suggestion;
      card.appendChild(suggestion);
    }

    container.appendChild(card);
  }
}

/** Build the full summary panel from API result. */
function buildSummary(result) {
  const analysis = result.analysis;
  const ranges = result.ranges;
  const insights = result.insights;

  // Gauges
  const gaugeRow = document.getElementById('gauge-row');
  const gauges = [];

  if (analysis.pitch) {
    gauges.push(renderGauge('Pitch (F0)', analysis.pitch.mean, 'Hz', ranges.pitch));
  }
  if (analysis.formants) {
    const f2 = analysis.formants.f2_median || (analysis.formants.whole_recording && analysis.formants.whole_recording.f2_median);
    if (f2) gauges.push(renderGauge('Resonance (F2)', f2, 'Hz', ranges.f2));
  }
  if (analysis.harmonicity) {
    gauges.push(renderGauge('HNR', analysis.harmonicity.mean_hnr_db, 'dB', ranges.hnr));
  }
  gaugeRow.innerHTML = gauges.join('');

  // Spectrum bars
  const spectrumBars = document.getElementById('spectrum-bars');
  let bars = '';
  if (analysis.pitch) {
    bars += renderSpectrumBar('Pitch (F0)', analysis.pitch.mean, 'Hz', ranges.pitch);
    if (analysis.pitch.std_dev !== undefined && ranges.pitch_variability) {
      bars += renderSpectrumBar('Pitch Variability', analysis.pitch.std_dev, 'Hz', ranges.pitch_variability);
    }
  }
  if (analysis.formants) {
    const f1 = analysis.formants.f1_median || (analysis.formants.whole_recording && analysis.formants.whole_recording.f1_median);
    const f2 = analysis.formants.f2_median || (analysis.formants.whole_recording && analysis.formants.whole_recording.f2_median);
    if (f1 && ranges.f1) bars += renderSpectrumBar('First Formant (F1)', f1, 'Hz', ranges.f1);
    if (f2) bars += renderSpectrumBar('Second Formant (F2)', f2, 'Hz', ranges.f2);
  }
  if (analysis.harmonicity) {
    bars += renderSpectrumBar('HNR', analysis.harmonicity.mean_hnr_db, 'dB', ranges.hnr);
  }
  spectrumBars.innerHTML = bars;

  // Radar chart
  const radarContainer = document.getElementById('radar-container');
  const radarMetrics = [];
  if (analysis.pitch && ranges.pitch) {
    radarMetrics.push({
      label: 'Pitch',
      pos: rangePosition(analysis.pitch.mean, ranges.pitch),
      cls: classify(analysis.pitch.mean, ranges.pitch),
    });
  }
  if (analysis.formants) {
    const f1 = analysis.formants.f1_median || (analysis.formants.whole_recording && analysis.formants.whole_recording.f1_median);
    const f2 = analysis.formants.f2_median || (analysis.formants.whole_recording && analysis.formants.whole_recording.f2_median);
    if (f1 && ranges.f1) {
      radarMetrics.push({ label: 'F1', pos: rangePosition(f1, ranges.f1), cls: classify(f1, ranges.f1) });
    }
    if (f2 && ranges.f2) {
      radarMetrics.push({ label: 'F2', pos: rangePosition(f2, ranges.f2), cls: classify(f2, ranges.f2) });
    }
  }
  if (analysis.harmonicity && ranges.hnr) {
    radarMetrics.push({
      label: 'HNR',
      pos: rangePosition(analysis.harmonicity.mean_hnr_db, ranges.hnr),
      cls: classify(analysis.harmonicity.mean_hnr_db, ranges.hnr),
    });
  }
  if (analysis.pitch && analysis.pitch.std_dev !== undefined && ranges.pitch_variability) {
    radarMetrics.push({
      label: 'Variability',
      pos: rangePosition(analysis.pitch.std_dev, ranges.pitch_variability),
      cls: classify(analysis.pitch.std_dev, ranges.pitch_variability),
    });
  }
  radarContainer.innerHTML = renderRadar(radarMetrics);

  // Insights
  const insightsList = document.getElementById('insights-list');
  renderInsights(insightsList, insights);

  // Transcript
  const card = document.getElementById('transcript-card');
  const text = document.getElementById('transcript-text');
  text.textContent = '';
  card.style.display = 'none';
  if (result.transcript && result.transcript.full_text) {
    text.textContent = result.transcript.full_text;
    card.style.display = 'block';
  }
}

window.buildSummary = buildSummary;
