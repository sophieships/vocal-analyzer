/**
 * Benchmark dashboard controller — fetches data from /api/benchmarks
 * and renders charts/tables using BenchCharts helpers.
 */

/* global BenchCharts */

var BenchmarkDashboard = (function () {
  'use strict';

  var _initialized = false;
  var _historyRecords = [];
  var _tolerances = {};
  var _latestRunResults = [];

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
          throw new Error(body.error || 'Request failed (' + resp.status + ')');
        });
      }
      return resp.json();
    });
  }

  // ── History ─────────────────────────────────────────

  function loadHistory() {
    var suite = _suiteFilter ? _suiteFilter.value : '';
    var url = '/api/benchmarks/history?limit=200';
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
  }

  // ── Run detail ──────────────────────────────────────

  function loadRunDetail(runId) {
    var detailPanel = document.getElementById('bench-run-detail');
    if (!detailPanel) return;

    fetchJSON('/api/benchmarks/runs/' + runId)
      .then(function (data) {
        detailPanel.hidden = false;

        var title = document.getElementById('bench-run-title');
        if (title) title.textContent = 'Run: ' + runId;

        var metaEl = document.getElementById('bench-run-meta');
        if (metaEl && data.metadata) {
          var git = data.metadata.git || {};
          var env = data.metadata.environment || {};
          metaEl.innerHTML =
            '<div class="bench-run-meta">' +
            '<span>' + esc(git.branch || '') + '@' + esc(git.short_sha || '') +
            (git.dirty ? ' <em>(dirty)</em>' : '') + '</span>' +
            '<span>Suite: ' + esc(data.metadata.suite || '') + '</span>' +
            '<span>' + esc((data.metadata.timestamp || '').substring(0, 19)) + '</span>' +
            '<span>' + esc(env.machine || '') + '</span>' +
            '<span>Results: ' + (data.result_count || 0) + '</span>' +
            '<span>Failures: ' + (data.failure_count || 0) + '</span>' +
            '</div>';
        }

        var compEl = document.getElementById('bench-run-comparison');
        if (compEl) {
          if (data.comparison && data.comparison.passed !== undefined) {
            var badge = data.comparison.passed ? 'bench-badge-pass' : 'bench-badge-fail';
            var label = data.comparison.passed ? 'PASSED' : 'FAILED';
            var warns = (data.comparison.warnings || []).length;
            compEl.innerHTML =
              '<span class="bench-badge ' + badge + '">' + label + '</span>' +
              (warns ? ' <span class="bench-badge bench-badge-warn">' + warns + ' warning' + (warns > 1 ? 's' : '') + '</span>' : '');
          } else {
            compEl.innerHTML = '<span style="color:var(--text-dim);font-size:0.8rem;">Baseline comparison not run</span>';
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

  function loadRunResults(runId) {
    fetchJSON('/api/benchmarks/runs/' + runId + '/results')
      .then(function (data) {
        _latestRunResults = data.results || [];
        var tbody = document.getElementById('bench-results-body');
        if (!tbody) return;

        tbody.innerHTML = '';
        _latestRunResults.forEach(function (row) {
          var tr = document.createElement('tr');
          var pitchClass = (row.classifications || {}).pitch || '';
          var fdClass = (row.classifications || {}).formant_dispersion || '';
          var metrics = row.metrics || {};

          tr.innerHTML =
            '<td>' + esc(row.entry_id || '') + '</td>' +
            '<td>' + esc(row.dataset || '') + '</td>' +
            '<td class="bench-class-' + esc(pitchClass) + '">' + esc(pitchClass) + '</td>' +
            '<td class="bench-class-' + esc(fdClass) + '">' + esc(fdClass) + '</td>' +
            '<td>' + formatNum(metrics['pitch.median']) + '</td>' +
            '<td>' + formatNum(metrics['formants.f1_median']) + '</td>' +
            '<td>' + formatNum(metrics['formants.formant_dispersion_hz']) + '</td>';

          tbody.appendChild(tr);
        });
      })
      .catch(function (err) {
        console.error('Failed to load run results:', err);
        var tbody = document.getElementById('bench-results-body');
        if (tbody) {
          tbody.innerHTML = '<tr><td colspan="7" style="color:var(--error);text-align:center">' +
            esc('Failed to load results: ' + err.message) + '</td></tr>';
        }
      });
  }

  // ── Performance ─────────────────────────────────────

  function loadPerfHistory() {
    fetchJSON('/api/benchmarks/perf/history?limit=50')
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
    fetchJSON('/api/benchmarks/tolerances')
      .then(function (data) {
        _tolerances = data.tolerances || {};
        populateMetricSelect();
      })
      .catch(function (err) {
        console.error('Failed to load tolerances:', err);
      });
  }

  function populateMetricSelect() {
    var select = document.getElementById('bench-metric-select');
    if (!select) return;
    select.innerHTML = '';
    Object.keys(_tolerances).sort().forEach(function (key) {
      var opt = document.createElement('option');
      opt.value = key;
      opt.textContent = key;
      select.appendChild(opt);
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
      select.innerHTML = '';
      _latestRunResults.forEach(function (row) {
        var opt = document.createElement('option');
        opt.value = row.entry_id;
        opt.textContent = row.entry_id;
        select.appendChild(opt);
      });
      loadDrillDownData();
      return;
    }

    if (_historyRecords.length) {
      var latest = _historyRecords[_historyRecords.length - 1];
      if (latest.run_id) {
        fetchJSON('/api/benchmarks/runs/' + latest.run_id + '/results')
          .then(function (data) {
            _latestRunResults = data.results || [];
            populateEntrySelect();
          })
          .catch(function (err) {
            console.error('Failed to load entries for drill-down:', err);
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

    var url = '/api/benchmarks/compare?metric=' + encodeURIComponent(metric.value) +
      '&run_ids=' + encodeURIComponent(runIds.join(',')) +
      '&entry_id=' + encodeURIComponent(entry.value);

    fetchJSON(url)
      .then(function (data) {
        if (!data.entries || !data.entries.length) {
          if (emptyEl) emptyEl.hidden = false;
          return;
        }
        if (emptyEl) emptyEl.hidden = true;

        var title = document.getElementById('bench-drilldown-title');
        if (title) title.textContent = metric.value + ' — ' + entry.value;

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

  function formatNum(val) {
    if (val === null || val === undefined) return '—';
    if (typeof val === 'number') return val.toFixed(1);
    return esc(String(val));
  }

  function esc(str) {
    var el = document.createElement('span');
    el.textContent = str;
    return el.innerHTML;
  }

  function showEmpty(section) {
    var el = document.getElementById('bench-' + section + '-empty');
    if (el) el.hidden = false;
  }

  function showError(section, message) {
    var el = document.getElementById('bench-' + section + '-empty');
    if (el) {
      el.hidden = false;
      el.innerHTML = '<p style="color:var(--error)">' + esc(message) + '</p>';
    }
  }

  return { activate: activate };
})();
