/**
 * Chart.js wrapper functions for the benchmark dashboard.
 * Each function creates (or replaces) a chart on a given canvas element.
 */

/* global Chart */

var BenchCharts = (function () {
  'use strict';

  var _charts = {};

  function _destroy(key) {
    if (_charts[key]) {
      _charts[key].destroy();
      delete _charts[key];
    }
  }

  function _darkDefaults() {
    return {
      color: '#8B8FA3',
      borderColor: '#2A2E3D',
      backgroundColor: '#181B25',
    };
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

  function createHistoryChart(canvas, records, onClick) {
    _destroy('history');
    if (!canvas || typeof Chart === 'undefined') return null;

    var labels = records.map(function (r) { return r.short_sha; });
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
          x: { stacked: true, ticks: { color: '#555B6E', maxRotation: 45 }, grid: { color: '#2A2E3D' } },
          y: { stacked: true, beginAtZero: true, ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              title: function (items) {
                var idx = items[0].dataIndex;
                var r = records[idx];
                return (r.branch || '') + '@' + (r.short_sha || '');
              },
              afterTitle: function (items) {
                var r = records[items[0].dataIndex];
                return r.timestamp ? r.timestamp.substring(0, 19) : '';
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

    var labels = records.map(function (r) { return r.short_sha; });
    var bothData = records.map(function (r) { return r.both_median_ms; });
    var wholeData = records.map(function (r) { return r.whole_median_ms; });

    _charts['perfTiming'] = new Chart(canvas, {
      type: 'line',
      data: {
        labels: labels,
        datasets: [
          { label: 'Both (ms)', data: bothData, borderColor: '#E6C04A', backgroundColor: 'rgba(230,192,74,0.1)', fill: true, tension: 0.3 },
          { label: 'Whole (ms)', data: wholeData, borderColor: '#4A90D9', backgroundColor: 'rgba(74,144,217,0.1)', fill: true, tension: 0.3 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
          y: { beginAtZero: true, ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              title: function (items) {
                var r = records[items[0].dataIndex];
                return (r.branch || '') + '@' + (r.short_sha || '');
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

    var labels = records.map(function (r) { return r.short_sha; });
    var rssData = records.map(function (r) { return r.peak_rss_mb; });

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
          x: { ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
          y: { beginAtZero: true, ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: _tooltipDefaults(),
        },
      },
    });

    return _charts['perfMemory'];
  }

  function createDrillDownChart(canvas, compareData, tolerance) {
    _destroy('drilldown');
    if (!canvas || typeof Chart === 'undefined' || !compareData) return null;

    var labels = compareData.runs.map(function (r) { return r.short_sha; });
    var datasets = [];
    var colors = ['#E6C04A', '#4A90D9', '#D94A8C', '#5CE88C', '#E85C5C'];

    compareData.entries.forEach(function (entry, i) {
      datasets.push({
        label: entry.entry_id,
        data: entry.values,
        borderColor: colors[i % colors.length],
        backgroundColor: 'transparent',
        tension: 0.3,
        pointRadius: 3,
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
          x: { ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
          y: { ticks: { color: '#555B6E' }, grid: { color: '#2A2E3D' } },
        },
        plugins: {
          legend: { labels: { color: '#8B8FA3' } },
          tooltip: Object.assign({}, _tooltipDefaults(), {
            callbacks: {
              title: function (items) {
                var r = compareData.runs[items[0].dataIndex];
                return r ? (r.branch || '') + '@' + (r.short_sha || '') : '';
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
