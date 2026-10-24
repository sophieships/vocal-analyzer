import { BenchCharts } from './bench-charts';
import { loadChart } from './chart-runtime';
import { el } from './shared/dom-helpers';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import type { ApplicationOperations } from './application/operations';
import { benchmarkRecords, benchmarkRun, benchmarkResults, benchmarkComparison, benchmarkTolerances } from './benchmark-data';
import type { BenchmarkRecord, BenchmarkResult, MetricDetail } from './benchmark-data';

type BenchmarkOperations = Pick<ApplicationOperations, 'getBenchmarkHistory' | 'getBenchmarkRun' | 'getBenchmarkResults' | 'getBenchmarkPerformance' | 'getBenchmarkTolerances' | 'compareBenchmarks'>;

export function createBenchmarkDashboard(getApplication: () => BenchmarkOperations = () => application) {

  var _initialized = false;
  let _historyRecords: BenchmarkRecord[] = [];
  let _tolerances: string[] = [];
  let _latestRunResults: BenchmarkResult[] = [];

  const METRIC_LABELS: Record<string, string> = {
    'pitch.mean': 'Pitch Mean (Hz)',
    'pitch.median': 'Pitch Median (Hz)',
    'pitch.min': 'Pitch Min (Hz)',
    'pitch.max': 'Pitch Max (Hz)',
    'pitch.std_dev': 'Pitch Std Dev (Hz)',
    'pitch.std_dev_semitones': 'Pitch Std Dev (semitones)',
    'pitch.range': 'Pitch Range (Hz)',
    'pitch.percentage_voiced': 'Voiced %',
    'formants.f1_median': 'F1 Median (Hz)',
    'formants.f2_median': 'F2 Median (Hz)',
    'formants.f3_median': 'F3 Median (Hz)',
    'formants.f4_median': 'F4 Median (Hz)',
    'formants.formant_ceiling_hz': 'Formant Ceiling (Hz)',
    'formants.formant_dispersion_hz': 'Formant Dispersion (Hz)',
    'formants.vtl_cm': 'Vocal Tract Length (cm)',
    'formants.per_vowel.aggregate.f1_median': 'Per-Vowel F1 Median (Hz)',
    'formants.per_vowel.aggregate.f2_median': 'Per-Vowel F2 Median (Hz)',
    'formants.per_vowel.aggregate.f3_median': 'Per-Vowel F3 Median (Hz)',
    'harmonicity.mean_hnr_db': 'HNR Mean (dB)',
    'intensity.mean_db': 'Intensity Mean (dB)',
    'voice_quality.raw_h1_h2_db': 'H1-H2 Raw (dB)',
    'voice_quality.corrected_h1_h2_db': 'H1-H2 Corrected (dB)',
    'voice_quality.h1_a3_db': 'H1-A3 (dB)',
    'voice_quality.residual_h1_db': 'Residual H1 (dB)',
    'voice_quality.cpps_db': 'CPPS (dB)',
    'voice_quality.jitter_local_percent': 'Local Jitter (%)',
    'voice_quality.shimmer_local_percent': 'Local Shimmer (%)',
  };

  var _suiteFilter = document.querySelector<HTMLSelectElement>('#bench-suite-filter');
  var _benchTabs = document.querySelectorAll<HTMLButtonElement>('.bench-tab');
  const _panels: Record<string, HTMLElement | null> = {
    history: document.getElementById('bench-panel-history'),
    performance: document.getElementById('bench-panel-performance'),
    drilldown: document.getElementById('bench-panel-drilldown'),
  };

  function switchBenchTab(tabName: string) {
    _benchTabs.forEach(function (btn) {
      btn.classList.toggle('active', btn.dataset.benchTab === tabName);
    });
    Object.keys(_panels).forEach(function (key) {
      if (_panels[key]) _panels[key].classList.toggle('hidden', key !== tabName);
    });

    if (tabName === 'performance') loadPerfHistory();
    if (tabName === 'drilldown') initDrillDown();
  }

  _benchTabs.forEach(function (btn) {
    btn.addEventListener('click', function () {
      switchBenchTab(btn.dataset.benchTab ?? 'history');
    });
  });

  function activate() {
    if (!_initialized) {
      _initialized = true;
      // Chart.js downloads while the data loads. Drawing a chart retries a failed download and
      // reports its failure.
      loadChart().catch(() => undefined);
      loadHistory();
      loadTolerances();
    }
  }

  function metricLabel(key: string) {
    return METRIC_LABELS[key] || key;
  }

  function formatTimestamp(ts?: string) {
    if (!ts) return '';
    var d = new Date(ts);
    if (Number.isNaN(d.getTime())) return ts.substring(0, 19);
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  function loadHistory() {
    var suite = _suiteFilter ? _suiteFilter.value : '';
    getApplication().getBenchmarkHistory(suite)
      .then(function (data) {
        _historyRecords = benchmarkRecords(data);
        return renderHistoryChart();
      })
      .catch(function (err) {
        console.error('Failed to load benchmark history:', err);
        showError('history', errorMessage(err, 'Failed to load benchmark history.'));
      });
  }

  if (_suiteFilter) {
    _suiteFilter.addEventListener('change', function () {
      loadHistory();
    });
  }

  function renderHistoryChart() {
    var emptyEl = document.getElementById('bench-history-empty');
    var canvas = document.querySelector<HTMLCanvasElement>('#bench-history-chart');

    if (!_historyRecords.length) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }
    if (emptyEl) emptyEl.hidden = true;

    renderRecentRunsTable();
    return BenchCharts.createHistoryChart(canvas, _historyRecords, function (record) {
      if (record.run_id) loadRunDetail(record.run_id);
    });
  }

  function renderRecentRunsTable() {
    var tbody = document.getElementById('bench-runs-body');
    if (!tbody) return;

    var recent = _historyRecords.slice(-20).reverse();
    const rows: HTMLTableRowElement[] = [];
    recent.forEach(function (r) {
      if (!r.run_id) return;
      rows.push(el('tr', {
        class: 'bench-row-link',
        on: { click: function () { loadRunDetail(r.run_id!); } },
        children: [
          el('td', { text: formatTimestamp(r.timestamp) }),
          el('td', { text: shortBranch(r.branch) + ' @ ' + (r.short_sha || '') }),
          el('td', { text: r.suite || '' }),
          el('td', { text: r.pass_count || 0, class: 'bench-metric-pass' }),
          el('td', { text: r.warn_count || 0, class: (r.warn_count ?? 0) > 0 ? 'bench-metric-warn' : undefined }),
          el('td', { text: r.fail_count || 0, class: (r.fail_count ?? 0) > 0 ? 'bench-metric-fail' : undefined }),
        ],
      }));
    });
    tbody.replaceChildren(...rows);
  }

  function loadRunDetail(runId: string) {
    const detailPanel = document.getElementById('bench-run-detail');
    if (!detailPanel) return;

    getApplication().getBenchmarkRun(runId).then(benchmarkRun)
      .then(function (data) {
        detailPanel.hidden = false;

        var title = document.getElementById('bench-run-title');
        if (title) {
          var git = (data.metadata || {}).git || {};
          var ts = formatTimestamp((data.metadata || {}).timestamp);
          title.textContent = shortBranch(git.branch) + ' @ ' + (git.short_sha || '') +
            (git.dirty ? ' (uncommitted changes)' : '') + ' — ' + ts;
        }

        var metaEl = document.getElementById('bench-run-meta');
        if (metaEl && data.metadata) {
          var env = data.metadata.environment || {};
          var metaItems = [
            metaItem('Suite:', data.metadata.suite || ''),
            metaItem('Subset:', data.metadata.subset || 'all'),
            metaItem('Machine:', env.machine || ''),
            metaItem('Files analyzed:', data.result_count || 0),
          ];
          if (data.failure_count) {
            metaItems.push(metaItem('Failures:', data.failure_count, 'color:var(--rust)'));
          }
          metaEl.replaceChildren(el('div', { class: 'bench-run-meta', children: metaItems }));
        }

        var compEl = document.getElementById('bench-run-comparison');
        if (compEl) {
          if (data.comparison && data.comparison.passed !== undefined) {
            var badge = data.comparison.passed ? 'bench-badge-pass' : 'bench-badge-fail';
            var label = data.comparison.passed ? 'BASELINE: PASSED' : 'BASELINE: FAILED';
            var warns = (data.comparison.warnings || []).length;
            const compNodes: Node[] = [el('span', { class: 'bench-badge ' + badge, text: label })];
            if (warns) {
              compNodes.push(document.createTextNode(' '));
              compNodes.push(el('span', {
                class: 'bench-badge bench-badge-warn',
                text: warns + ' warning' + (warns > 1 ? 's' : ''),
              }));
            }
            compEl.replaceChildren(...compNodes);
          } else {
            compEl.replaceChildren(el('span', {
              style: 'color:var(--fog-2);font-size:0.8rem;',
              text: 'Baseline comparison not yet run for this benchmark',
            }));
          }
        }

        loadRunResults(runId);
      })
      .catch(function (err) {
        console.error('Failed to load run detail:', err);
        detailPanel.hidden = false;
        var title = document.getElementById('bench-run-title');
        if (title) title.textContent = 'Failed to load run: ' + err.message;
      });
  }

  var DETAIL_COLUMNS = [
    { key: 'pitch.median', label: 'Pitch Median (Hz)' },
    { key: 'formants.f1_median', label: 'F1 (Hz)' },
    { key: 'formants.formant_dispersion_hz', label: 'Formant Disp. (Hz)' },
    { key: 'harmonicity.mean_hnr_db', label: 'HNR (dB)' },
  ];

  function loadRunResults(runId: string) {
    getApplication().getBenchmarkResults(runId).then(benchmarkResults)
      .then(function (data) {
        _latestRunResults = data.results || [];
        var hasBaseline = data.has_baseline;
        var thead = document.querySelector('#bench-results-table thead tr');
        var tbody = document.getElementById('bench-results-body');
        if (!tbody) return;

        if (thead) {
          var headLabels = ['Audio File', 'Corpus', 'Pitch Class', 'Formant Class']
            .concat(DETAIL_COLUMNS.map(function (col) { return col.label; }));
          thead.replaceChildren(
            ...headLabels.map(function (label) { return el('th', { text: label }); })
          );
        }

        var bodyRows = _latestRunResults.map(function (row) {
          var pitchClass = (row.classifications || {}).pitch || '';
          var fdClass = (row.classifications || {}).formant_dispersion || '';
          var details = row.metric_details || {};

          var cells = [
            el('td', { text: entryLabel(row.entry_id) }),
            el('td', { text: row.dataset || '' }),
            el('td', { class: 'bench-class-' + pitchClass, text: pitchClass }),
            el('td', { class: 'bench-class-' + fdClass, text: fdClass }),
          ];
          DETAIL_COLUMNS.forEach(function (col) {
            cells.push(metricCell(details[col.key]));
          });
          return el('tr', { children: cells });
        });
        tbody.replaceChildren(...bodyRows);

        var baselineNote = document.getElementById('bench-baseline-note');
        if (baselineNote) {
          baselineNote.textContent = hasBaseline
            ? 'Comparing against latest blessed baseline. Green = within tolerance, red = outside tolerance.'
            : 'No baseline available for this suite.';
          baselineNote.style.color = hasBaseline ? 'var(--fog-2)' : 'var(--amber-ink)';
        }
      })
      .catch(function (err) {
        console.error('Failed to load run results:', err);
        var tbody = document.getElementById('bench-results-body');
        if (tbody) {
          tbody.replaceChildren(el('tr', { children: [
            el('td', {
              attrs: { colspan: '8' },
              style: 'color:var(--rust);text-align:center',
              text: 'Failed to load results: ' + err.message,
            }),
          ] }));
        }
      });
  }

  function loadPerfHistory() {
    getApplication().getBenchmarkPerformance()
      .then(function (data) {
        const records = benchmarkRecords(data);
        var emptyEl = document.getElementById('bench-perf-empty');

        if (!records.length) {
          if (emptyEl) emptyEl.hidden = false;
          return;
        }
        if (emptyEl) emptyEl.hidden = true;

        return Promise.all([
          BenchCharts.createPerfTimingChart(
            document.querySelector<HTMLCanvasElement>('#bench-perf-timing-chart'),
            records
          ),
          BenchCharts.createPerfMemoryChart(
            document.querySelector<HTMLCanvasElement>('#bench-perf-memory-chart'),
            records
          ),
        ]);
      })
      .catch(function (err) {
        console.error('Failed to load perf history:', err);
        showError('perf', errorMessage(err, 'Failed to load performance history.'));
      });
  }

  function loadTolerances() {
    getApplication().getBenchmarkTolerances()
      .then(function (data) {
        _tolerances = benchmarkTolerances(data);
        populateMetricSelect();
      })
      .catch(function (err) {
        console.error('Failed to load tolerances:', err);
        showError('drilldown', errorMessage(err, 'Failed to load metric definitions.'));
      });
  }

  function populateMetricSelect() {
    const select = document.querySelector<HTMLSelectElement>('#bench-metric-select');
    if (!select) return;
    select.replaceChildren();

    const groups: Record<string, string[]> = {pitch: [], formants: [], voice_quality: [], other: []};
    _tolerances.slice().sort().forEach(function (key) {
      if (key.startsWith('pitch.')) groups.pitch.push(key);
      else if (key.startsWith('formants.')) groups.formants.push(key);
      else if (key.startsWith('voice_quality.')) groups.voice_quality.push(key);
      else groups.other.push(key);
    });

    const groupLabels: Record<string, string> = {pitch: 'Pitch', formants: 'Formants', voice_quality: 'Voice Quality', other: 'Other'};
    ['pitch', 'formants', 'voice_quality', 'other'].forEach(function (group) {
      if (!groups[group].length) return;
      var optgroup = document.createElement('optgroup');
      optgroup.label = groupLabels[group];
      groups[group].forEach(function (key) {
        var opt = document.createElement('option');
        opt.value = key;
        opt.textContent = metricLabel(key);
        optgroup.appendChild(opt);
      });
      select.appendChild(optgroup);
    });
  }

  function initDrillDown() {
    var metricSelect = document.querySelector<HTMLSelectElement>('#bench-metric-select');
    var entrySelect = document.querySelector<HTMLSelectElement>('#bench-entry-select');

    if (metricSelect) metricSelect.onchange = loadDrillDownData;
    if (entrySelect) entrySelect.onchange = loadDrillDownData;

    populateEntrySelect();
  }

  function populateEntrySelect() {
    const select = document.querySelector<HTMLSelectElement>('#bench-entry-select');
    if (!select) return;

    if (_latestRunResults.length) {
      select.replaceChildren();

      const byDataset: Record<string, BenchmarkResult[]> = {};
      _latestRunResults.forEach(function (row) {
        var ds = row.dataset || 'other';
        if (!byDataset[ds]) byDataset[ds] = [];
        byDataset[ds].push(row);
      });

      Object.keys(byDataset).sort().forEach(function (ds) {
        var optgroup = document.createElement('optgroup');
        optgroup.label = ds.replace(/_/g, ' ');
        byDataset[ds].forEach(function (row) {
          var opt = document.createElement('option');
          opt.value = row.entry_id;
          opt.textContent = entryLabel(row.entry_id);
          optgroup.appendChild(opt);
        });
        select.appendChild(optgroup);
      });

      loadDrillDownData();
      return;
    }

    if (_historyRecords.length) {
      var latest = _historyRecords[_historyRecords.length - 1];
      if (latest.run_id) {
        getApplication().getBenchmarkResults(latest.run_id).then(benchmarkResults)
          .then(function (data) {
            _latestRunResults = data.results || [];
            populateEntrySelect();
          })
          .catch(function (err) {
            console.error('Failed to load entries for drill-down:', err);
            showError('drilldown', 'Failed to load audio entries.');
          });
      }
    }
  }

  function loadDrillDownData() {
    const metric = document.querySelector<HTMLSelectElement>('#bench-metric-select');
    const entry = document.querySelector<HTMLSelectElement>('#bench-entry-select');
    var emptyEl = document.getElementById('bench-drilldown-empty');

    if (!metric || !metric.value || !entry || !entry.value) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    var recentRuns = _historyRecords.slice(-20);
    var runIds = recentRuns
      .filter(function (r) { return r.run_id; })
      .map(function (r) { return r.run_id!; })
      .slice(-10);

    if (!runIds.length) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    getApplication().compareBenchmarks(metric.value, runIds, entry.value).then(benchmarkComparison)
      .then(function (data) {
        if (!data.entries || !data.entries.length) {
          if (emptyEl) emptyEl.hidden = false;
          return;
        }
        if (emptyEl) emptyEl.hidden = true;

        var title = document.getElementById('bench-drilldown-title');
        if (title) title.textContent = metricLabel(metric.value) + ' — ' + entryLabel(entry.value);

        return BenchCharts.createDrillDownChart(
          document.querySelector<HTMLCanvasElement>('#bench-drilldown-chart'),
          data
        );
      })
      .catch(function (err) {
        console.error('Failed to load drill-down data:', err);
        showError('drilldown', 'Failed to load metric data.');
      });
  }

  function metaItem(label: string, value: string | number, style?: string) {
    return el('span', {
      class: 'bench-meta-item',
      style: style,
      children: [el('strong', { text: label }), document.createTextNode(' ' + value)],
    });
  }

  function showError(section: string, message: string) {
    var host = document.getElementById('bench-' + section + '-empty');
    if (host) {
      host.hidden = false;
      host.replaceChildren(el('p', { style: 'color:var(--rust)', text: message }));
    }
  }

  return { activate: activate };
}

let dashboard: ReturnType<typeof createBenchmarkDashboard> | undefined;
export const BenchmarkDashboard = { activate() { (dashboard ??= createBenchmarkDashboard()).activate(); } };

export function entryLabel(entryId?: string) {
    if (!entryId) return '';
    return entryId
      .replace(/^control-/, 'Control: ')
      .replace(/-/g, ' ');
  }

export function shortBranch(branch?: string) {
    if (!branch) return '';
    return branch.replace(/^(feat|fix|chore|docs|test)\//, '');
  }

export function metricCell(detail?: MetricDetail | null) {
    if (!detail || detail.value === null || detail.value === undefined) {
      return el('td', { text: '—' });
    }
    var val = detail.value.toFixed(1);
    if (detail.status === 'pass') {
      var exp = detail.expected != null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-pass', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp + ' (±' + detail.allowed!.toFixed(1) + ')',
        }),
      ] });
    }
    if (detail.status === 'fail') {
      var exp2 = detail.expected != null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-fail', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp2
            + (detail.allowed != null ? ' (±' + detail.allowed.toFixed(1) + ')' : '')
            + (detail.delta != null ? ', off by ' + detail.delta.toFixed(1) : ''),
        }),
      ] });
    }
    return el('td', { text: val });
  }

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApplicationError && ['CAPABILITY_UNAVAILABLE', 'CAPABILITY_UNSUPPORTED'].includes(error.code)
    ? error.message : fallback;
}
