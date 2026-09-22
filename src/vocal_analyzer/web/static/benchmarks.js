import { BenchCharts } from "./bench-charts.js";

/**
 * Benchmark dashboard controller — fetches data from /api/v1/benchmarks
 * and renders charts/tables using BenchCharts helpers.
 */

/* global BenchCharts */

export var BenchmarkDashboard = (function () {
  'use strict';

  // Shared element builder (dom-helpers.js, loaded before this script). The
  // dashboard builds every table/panel through this instead of raw-HTML
  // string-building (issue #329). A local alias keeps call sites terse; the
  // issue anticipated a local el() copy only because dom-helpers.js might not
  // have landed yet — it has, so we alias the canonical one.
  var el = window.vaDom.el;

  var _initialized = false;
  var _historyRecords = [];
  var _tolerances = {};
  var _latestRunResults = [];

  var METRIC_LABELS = {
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

  // DOM refs
  var _suiteFilter = document.getElementById('bench-suite-filter');
  var _benchTabs = document.querySelectorAll('.bench-tab');
  var _panels = {
    history: document.getElementById('bench-panel-history'),
    performance: document.getElementById('bench-panel-performance'),
    drilldown: document.getElementById('bench-panel-drilldown'),
  };

  // ── Sub-tab switching ───────────────────────────────

  function switchBenchTab(tabName) {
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
      switchBenchTab(btn.dataset.benchTab);
    });
  });

  // ── Activation ──────────────────────────────────────

  function activate() {
    if (!_initialized) {
      _initialized = true;
      loadHistory();
      loadTolerances();
    }
  }

  // ── Fetch helper ────────────────────────────────────

  function fetchJSON(url) {
    return fetch(url).then(function (resp) {
      if (!resp.ok) {
        return resp.json().catch(function () { return {}; }).then(function (body) {
          // Prefer ``message`` from the structured envelope; fall back
          // to ``error`` so an older server still produces a sensible
          // string.
          throw new Error(
            body.message || body.error || 'Request failed (' + resp.status + ')'
          );
        });
      }
      return resp.json();
    });
  }

  // ── Human-readable helpers ──────────────────────────

  function metricLabel(key) {
    return METRIC_LABELS[key] || key;
  }

  function entryLabel(entryId) {
    if (!entryId) return '';
    return entryId
      .replace(/^control-/, 'Control: ')
      .replace(/-/g, ' ');
  }

  function formatTimestamp(ts) {
    if (!ts) return '';
    var d = new Date(ts);
    if (isNaN(d)) return ts.substring(0, 19);
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  function shortBranch(branch) {
    if (!branch) return '';
    return branch.replace(/^(feat|fix|chore|docs|test)\//, '');
  }

  // ── History ─────────────────────────────────────────

  function loadHistory() {
    var suite = _suiteFilter ? _suiteFilter.value : '';
    var url = window.apiClient.benchmarkHistory();
    if (suite) url += '&suite=' + encodeURIComponent(suite);

    fetchJSON(url)
      .then(function (data) {
        _historyRecords = data.records || [];
        renderHistoryChart();
      })
      .catch(function (err) {
        console.error('Failed to load benchmark history:', err);
        showError('history', 'Failed to load benchmark history.');
      });
  }

  if (_suiteFilter) {
    _suiteFilter.addEventListener('change', function () {
      loadHistory();
    });
  }

  function renderHistoryChart() {
    var emptyEl = document.getElementById('bench-history-empty');
    var canvas = document.getElementById('bench-history-chart');

    if (!_historyRecords.length) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }
    if (emptyEl) emptyEl.hidden = true;

    BenchCharts.createHistoryChart(canvas, _historyRecords, function (record) {
      if (record.run_id) loadRunDetail(record.run_id);
    });

    renderRecentRunsTable();
  }

  function renderRecentRunsTable() {
    var tbody = document.getElementById('bench-runs-body');
    if (!tbody) return;

    var recent = _historyRecords.slice(-20).reverse();
    var rows = [];
    recent.forEach(function (r) {
      if (!r.run_id) return;
      rows.push(el('tr', {
        style: 'cursor:pointer',
        on: { click: function () { loadRunDetail(r.run_id); } },
        children: [
          el('td', { text: formatTimestamp(r.timestamp) }),
          el('td', { text: shortBranch(r.branch) + ' @ ' + (r.short_sha || '') }),
          el('td', { text: r.suite || '' }),
          el('td', { text: r.pass_count || 0, style: 'color:var(--success)' }),
          el('td', { text: r.warn_count || 0, class: r.warn_count > 0 ? 'bench-class-andro' : undefined }),
          el('td', { text: r.fail_count || 0, class: r.fail_count > 0 ? 'bench-metric-fail' : undefined }),
        ],
      }));
    });
    tbody.replaceChildren(...rows);
  }

  // ── Run detail ──────────────────────────────────────

  function loadRunDetail(runId) {
    var detailPanel = document.getElementById('bench-run-detail');
    if (!detailPanel) return;

    fetchJSON(window.apiClient.benchmarkRun(runId))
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
            metaItems.push(metaItem('Failures:', data.failure_count, 'color:var(--error)'));
          }
          metaEl.replaceChildren(el('div', { class: 'bench-run-meta', children: metaItems }));
        }

        var compEl = document.getElementById('bench-run-comparison');
        if (compEl) {
          if (data.comparison && data.comparison.passed !== undefined) {
            var badge = data.comparison.passed ? 'bench-badge-pass' : 'bench-badge-fail';
            var label = data.comparison.passed ? 'BASELINE: PASSED' : 'BASELINE: FAILED';
            var warns = (data.comparison.warnings || []).length;
            var compNodes = [el('span', { class: 'bench-badge ' + badge, text: label })];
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
              style: 'color:var(--text-dim);font-size:0.8rem;',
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

  // Returns a <td> DOM node (previously an HTML string). The &plusmn; entity
  // becomes a literal ± now that the text goes through textContent.
  function metricCell(detail) {
    if (!detail || detail.value === null || detail.value === undefined) {
      return el('td', { text: '—' });
    }
    var val = detail.value.toFixed(1);
    if (detail.status === 'pass') {
      var exp = detail.expected !== null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-pass', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp + ' (±' + detail.allowed.toFixed(1) + ')',
        }),
      ] });
    }
    if (detail.status === 'fail') {
      var exp2 = detail.expected !== null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-fail', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp2 + ' (±' + detail.allowed.toFixed(1)
            + '), off by ' + detail.delta.toFixed(1),
        }),
      ] });
    }
    return el('td', { text: val });
  }

  function loadRunResults(runId) {
    fetchJSON(window.apiClient.benchmarkRunResults(runId))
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
          baselineNote.style.color = hasBaseline ? 'var(--text-dim)' : 'var(--andro)';
        }
      })
      .catch(function (err) {
        console.error('Failed to load run results:', err);
        var tbody = document.getElementById('bench-results-body');
        if (tbody) {
          tbody.replaceChildren(el('tr', { children: [
            el('td', {
              attrs: { colspan: '8' },
              style: 'color:var(--error);text-align:center',
              text: 'Failed to load results: ' + err.message,
            }),
          ] }));
        }
      });
  }

  // ── Performance ─────────────────────────────────────

  function loadPerfHistory() {
    fetchJSON(window.apiClient.benchmarkPerfHistory())
      .then(function (data) {
        var records = data.records || [];
        var emptyEl = document.getElementById('bench-perf-empty');

        if (!records.length) {
          if (emptyEl) emptyEl.hidden = false;
          return;
        }
        if (emptyEl) emptyEl.hidden = true;

        BenchCharts.createPerfTimingChart(
          document.getElementById('bench-perf-timing-chart'),
          records
        );
        BenchCharts.createPerfMemoryChart(
          document.getElementById('bench-perf-memory-chart'),
          records
        );
      })
      .catch(function (err) {
        console.error('Failed to load perf history:', err);
        showError('perf', 'Failed to load performance history.');
      });
  }

  // ── Drill-down ──────────────────────────────────────

  function loadTolerances() {
    fetchJSON(window.apiClient.benchmarkTolerances())
      .then(function (data) {
        _tolerances = data.tolerances || {};
        populateMetricSelect();
      })
      .catch(function (err) {
        console.error('Failed to load tolerances:', err);
        showError('drilldown', 'Failed to load metric definitions.');
      });
  }

  function populateMetricSelect() {
    var select = document.getElementById('bench-metric-select');
    if (!select) return;
    select.replaceChildren();

    var groups = {pitch: [], formants: [], voice_quality: [], other: []};
    Object.keys(_tolerances).sort().forEach(function (key) {
      if (key.startsWith('pitch.')) groups.pitch.push(key);
      else if (key.startsWith('formants.')) groups.formants.push(key);
      else if (key.startsWith('voice_quality.')) groups.voice_quality.push(key);
      else groups.other.push(key);
    });

    var groupLabels = {pitch: 'Pitch', formants: 'Formants', voice_quality: 'Voice Quality', other: 'Other'};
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
    var metricSelect = document.getElementById('bench-metric-select');
    var entrySelect = document.getElementById('bench-entry-select');

    if (metricSelect) metricSelect.onchange = loadDrillDownData;
    if (entrySelect) entrySelect.onchange = loadDrillDownData;

    populateEntrySelect();
  }

  function populateEntrySelect() {
    var select = document.getElementById('bench-entry-select');
    if (!select) return;

    if (_latestRunResults.length) {
      select.replaceChildren();

      var byDataset = {};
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
        fetchJSON(window.apiClient.benchmarkRunResults(latest.run_id))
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
    var metric = document.getElementById('bench-metric-select');
    var entry = document.getElementById('bench-entry-select');
    var emptyEl = document.getElementById('bench-drilldown-empty');

    if (!metric || !metric.value || !entry || !entry.value) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    var recentRuns = _historyRecords.slice(-20);
    var runIds = recentRuns
      .filter(function (r) { return r.run_id; })
      .map(function (r) { return r.run_id; })
      .slice(-10);

    if (!runIds.length) {
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    var url = window.apiClient.benchmarkCompare(metric.value, runIds) +
      '&entry_id=' + encodeURIComponent(entry.value);

    fetchJSON(url)
      .then(function (data) {
        if (!data.entries || !data.entries.length) {
          if (emptyEl) emptyEl.hidden = false;
          return;
        }
        if (emptyEl) emptyEl.hidden = true;

        var title = document.getElementById('bench-drilldown-title');
        if (title) title.textContent = metricLabel(metric.value) + ' — ' + entryLabel(entry.value);

        var tol = _tolerances[metric.value] || null;
        BenchCharts.createDrillDownChart(
          document.getElementById('bench-drilldown-chart'),
          data,
          tol
        );
      })
      .catch(function (err) {
        console.error('Failed to load drill-down data:', err);
        showError('drilldown', 'Failed to load metric data.');
      });
  }

  // ── Helpers ─────────────────────────────────────────

  // <span class="bench-meta-item"><strong>Label</strong> value</span>. The
  // trailing text node reproduces the space between the bold label and value.
  function metaItem(label, value, style) {
    return el('span', {
      class: 'bench-meta-item',
      style: style,
      children: [el('strong', { text: label }), document.createTextNode(' ' + value)],
    });
  }

  function showError(section, message) {
    var host = document.getElementById('bench-' + section + '-empty');
    if (host) {
      host.hidden = false;
      host.replaceChildren(el('p', { style: 'color:var(--error)', text: message }));
    }
  }

  return { activate: activate };
})();
