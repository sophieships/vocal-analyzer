/**
 * Chart.js wrapper functions for the benchmark dashboard.
 * Each function creates (or replaces) a chart on a given canvas element.
 */

/* global Chart */

export var BenchCharts = (function () {
  'use strict';

  var _charts = {};

  function _destroy(key) {
    if (_charts[key]) {
      _charts[key].destroy();
      delete _charts[key];
    }
  }

  function _tooltipDefaults() {
    return {
      backgroundColor: '#1E2230',
      titleColor: '#E8E9ED',
      bodyColor: '#8B8FA3',
      borderColor: '#2A2E3D',
      borderWidth: 1,
    };
  }

  function _formatDate(ts) {
    if (!ts) return '';
    var d = new Date(ts);
    if (isNaN(d)) return ts.substring(0, 10);
    var months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    return months[d.getMonth()] + ' ' + d.getDate();
  }

  function _shortBranch(branch) {
    if (!branch) return '';
    return branch.replace(/^(feat|fix|chore|docs|test)\//, '').substring(0, 20);
  }

  function createHistoryChart(canvas, records, onClick) {
    _destroy('history');
    if (!canvas || typeof Chart === 'undefined') return null;

    var labels = records.map(function (r) {
      return _formatDate(r.timestamp);
    });
    var passData = records.map(function (r) { return r.pass_count || 0; });
    var warnData = records.map(function (r) { return r.warn_count || 0; });
    var failData = records.map(function (r) { return r.fail_count || 0; });

    _charts['history'] = new Chart(canvas, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Pass', data: passData, backgroundColor: '#5CE88C', stack: 'counts' },
          { label: 'Warn', data: warnData, backgroundColor: '#E6C04A', stack: 'counts' },
          { label: 'Fail', data: failData, backgroundColor: '#E85C5C', stack: 'counts' },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: {
            stacked: true,
            ticks: {
              color: '#555B6E',
              maxRotation: 45,
              maxTicksLimit: 30,
              autoSkip: true,
            },
            grid: { color: '#2A2E3D' },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            title: { display: true, text: 'File Count', color: '#8B8FA3' },
            ticks: { color: '#555B6E' },
            grid: { color: '#2A2E3D' },
          },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              title: function (items) {
                var r = records[items[0].dataIndex];
                return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
              },
              afterTitle: function (items) {
                var r = records[items[0].dataIndex];
                var ts = r.timestamp ? new Date(r.timestamp).toLocaleString() : '';
                var suite = r.suite || '';
                return ts + (suite ? '\nSuite: ' + suite : '');
              },
            },
          }),
        },
        onClick: function (_event, elements) {
          if (elements.length && onClick) {
            onClick(records[elements[0].index]);
          }
        },
      },
    });

    return _charts['history'];
  }

  function createPerfTimingChart(canvas, records) {
    _destroy('perfTiming');
    if (!canvas || typeof Chart === 'undefined') return null;

    var labels = records.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    var bothData = records.map(function (r) {
      return r.both_median_ms ? (r.both_median_ms / 1000).toFixed(2) : null;
    });
    var wholeData = records.map(function (r) {
      return r.whole_median_ms ? (r.whole_median_ms / 1000).toFixed(2) : null;
    });

    _charts['perfTiming'] = new Chart(canvas, {
      type: 'line',
      data: {
        labels: labels,
        datasets: [
          { label: 'Both modes (s)', data: bothData, borderColor: '#E6C04A', backgroundColor: 'rgba(230,192,74,0.1)', fill: true, tension: 0.3 },
          { label: 'Whole only (s)', data: wholeData, borderColor: '#4A90D9', backgroundColor: 'rgba(74,144,217,0.1)', fill: true, tension: 0.3 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: '#555B6E', maxTicksLimit: 10 }, grid: { color: '#2A2E3D' } },
          y: {
            beginAtZero: true,
            title: { display: true, text: 'Seconds', color: '#8B8FA3' },
            ticks: { color: '#555B6E' },
            grid: { color: '#2A2E3D' },
          },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              label: function (ctx) {
                return ctx.dataset.label + ': ' + ctx.parsed.y + 's';
              },
            },
          }),
        },
      },
    });

    return _charts['perfTiming'];
  }

  function createPerfMemoryChart(canvas, records) {
    _destroy('perfMemory');
    if (!canvas || typeof Chart === 'undefined') return null;

    var labels = records.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    var rssData = records.map(function (r) {
      return r.peak_rss_mb ? Math.round(r.peak_rss_mb) : null;
    });

    _charts['perfMemory'] = new Chart(canvas, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Peak RSS (MB)', data: rssData, backgroundColor: '#D94A8C' },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: '#555B6E', maxTicksLimit: 10 }, grid: { color: '#2A2E3D' } },
          y: {
            beginAtZero: true,
            title: { display: true, text: 'MB', color: '#8B8FA3' },
            ticks: { color: '#555B6E' },
            grid: { color: '#2A2E3D' },
          },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              label: function (ctx) {
                return ctx.parsed.y + ' MB';
              },
            },
          }),
        },
      },
    });

    return _charts['perfMemory'];
  }

  function createDrillDownChart(canvas, compareData, tolerance) {
    _destroy('drilldown');
    if (!canvas || typeof Chart === 'undefined' || !compareData) return null;

    var labels = compareData.runs.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    var datasets = [];
    var colors = ['#E6C04A', '#4A90D9', '#D94A8C', '#5CE88C', '#E85C5C'];

    compareData.entries.forEach(function (entry, i) {
      datasets.push({
        label: entry.entry_id,
        data: entry.values,
        borderColor: colors[i % colors.length],
        backgroundColor: 'transparent',
        tension: 0.3,
        pointRadius: 4,
        spanGaps: false,
      });
    });

    _charts['drilldown'] = new Chart(canvas, {
      type: 'line',
      data: { labels: labels, datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: '#555B6E', maxTicksLimit: 10 }, grid: { color: '#2A2E3D' } },
          y: {
            title: { display: true, text: compareData.metric || 'Value', color: '#8B8FA3' },
            ticks: { color: '#555B6E' },
            grid: { color: '#2A2E3D' },
          },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              title: function (items) {
                var r = compareData.runs[items[0].dataIndex];
                if (!r) return '';
                var ts = r.timestamp ? new Date(r.timestamp).toLocaleString() : '';
                return r.branch + ' @ ' + r.short_sha + (ts ? '\n' + ts : '');
              },
            },
          }),
        },
      },
    });

    return _charts['drilldown'];
  }

  return {
    createHistoryChart: createHistoryChart,
    createPerfTimingChart: createPerfTimingChart,
    createPerfMemoryChart: createPerfMemoryChart,
    createDrillDownChart: createDrillDownChart,
  };
})();
