import type { Chart, ChartDataset, TooltipItem } from 'chart.js';
import { loadChart } from './chart-runtime';
import type { BenchmarkRecord, BenchmarkComparison } from './benchmark-data';
import { resolveTokenRgba } from './studio/timeline-palette';

export const BenchCharts = (function () {
  'use strict';

  const _charts: Partial<Record<string, Chart<'bar' | 'line'>>> = {};
  // How to draw each chart again, so a theme toggle repaints it in the new tokens.
  const _redraw: Partial<Record<string, () => void>> = {};
  let _followsTheme = false;

  function _track(key: string, redraw: () => void) {
    _redraw[key] = redraw;
    if (_followsTheme) return;
    _followsTheme = true;
    window.addEventListener('va-theme-change', function () {
      Object.values(_redraw).forEach(function (draw) { draw!(); });
    });
  }

  // A canvas cannot use var(), so the charts read the theme tokens (tokens.css)
  // each time they draw.
  function _palette() {
    var cs = window.getComputedStyle(document.documentElement);
    function token(name: string) { return cs.getPropertyValue(name).trim(); }
    return {
      tick: token('--fog-2'),
      label: token('--fog'),
      grid: token('--line'),
      pass: token('--mint'),
      warn: token('--amber-fill'),
      fail: token('--rust'),
      amber: token('--amber-fill'),
      azure: token('--azure'),
      tooltip: {
        backgroundColor: token('--raise'),
        titleColor: token('--chalk'),
        bodyColor: token('--fog'),
        borderColor: token('--line-2'),
        borderWidth: 1,
      },
      series: [token('--amber-fill'), token('--azure'), token('--rust'), token('--mint'), token('--fog')],
    };
  }

  function _destroy(key: string) {
    if (_charts[key]) {
      _charts[key].destroy();
      delete _charts[key];
    }
  }

  function _formatDate(ts?: string) {
    if (!ts) return '';
    var d = new Date(ts);
    if (Number.isNaN(d.getTime())) return ts.substring(0, 10);
    var months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    return months[d.getMonth()] + ' ' + d.getDate();
  }

  function _shortBranch(branch?: string) {
    if (!branch) return '';
    return branch.replace(/^(feat|fix|chore|docs|test)\//, '').substring(0, 20);
  }

  async function createHistoryChart(canvas: HTMLCanvasElement | null, records: BenchmarkRecord[], onClick?: (record: BenchmarkRecord) => void) {
    const Chart = await loadChart();
    _destroy('history');
    if (!canvas) return null;
    _track('history', function () { void createHistoryChart(canvas, records, onClick); });
    var p = _palette();

    var labels = records.map(function (r) {
      return _formatDate(r.timestamp);
    });
    var passData = records.map(function (r) { return r.pass_count || 0; });
    var warnData = records.map(function (r) { return r.warn_count || 0; });
    var failData = records.map(function (r) { return r.fail_count || 0; });

    _charts['history'] = new Chart<'bar' | 'line'>(canvas, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Pass', data: passData, backgroundColor: p.pass, stack: 'counts' },
          { label: 'Warn', data: warnData, backgroundColor: p.warn, stack: 'counts' },
          { label: 'Fail', data: failData, backgroundColor: p.fail, stack: 'counts' },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: {
            stacked: true,
            ticks: {
              color: p.tick,
              maxRotation: 45,
              maxTicksLimit: 30,
              autoSkip: true,
            },
            grid: { color: p.grid },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            title: { display: true, text: 'File Count', color: p.label },
            ticks: { color: p.tick },
            grid: { color: p.grid },
          },
        },
        plugins: {
          legend: { labels: { color: p.label } },
          tooltip: Object.assign({}, p.tooltip, {
            callbacks: {
              title: function (items: TooltipItem<'bar' | 'line'>[]) {
                var r = records[items[0].dataIndex];
                return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
              },
              afterTitle: function (items: TooltipItem<'bar' | 'line'>[]) {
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

  async function createPerfTimingChart(canvas: HTMLCanvasElement | null, records: BenchmarkRecord[]) {
    const Chart = await loadChart();
    _destroy('perfTiming');
    if (!canvas) return null;
    _track('perfTiming', function () { void createPerfTimingChart(canvas, records); });
    var p = _palette();

    var labels = records.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    var bothData = records.map(function (r) {
      return r.both_median_ms ? Number((r.both_median_ms / 1000).toFixed(2)) : null;
    });
    var wholeData = records.map(function (r) {
      return r.whole_median_ms ? Number((r.whole_median_ms / 1000).toFixed(2)) : null;
    });

    _charts['perfTiming'] = new Chart<'bar' | 'line'>(canvas, {
      type: 'line',
      data: {
        labels: labels,
        datasets: [
          { label: 'Both modes (s)', data: bothData, borderColor: p.amber, backgroundColor: resolveTokenRgba(p.amber, 0.1) ?? undefined, fill: true, tension: 0.3 },
          { label: 'Whole only (s)', data: wholeData, borderColor: p.azure, backgroundColor: resolveTokenRgba(p.azure, 0.1) ?? undefined, fill: true, tension: 0.3 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: p.tick, maxTicksLimit: 10 }, grid: { color: p.grid } },
          y: {
            beginAtZero: true,
            title: { display: true, text: 'Seconds', color: p.label },
            ticks: { color: p.tick },
            grid: { color: p.grid },
          },
        },
        plugins: {
          legend: { labels: { color: p.label } },
          tooltip: Object.assign({}, p.tooltip, {
            callbacks: {
              label: function (ctx: TooltipItem<'bar' | 'line'>) {
                return ctx.dataset.label + ': ' + ctx.parsed.y + 's';
              },
            },
          }),
        },
      },
    });

    return _charts['perfTiming'];
  }

  async function createPerfMemoryChart(canvas: HTMLCanvasElement | null, records: BenchmarkRecord[]) {
    const Chart = await loadChart();
    _destroy('perfMemory');
    if (!canvas) return null;
    _track('perfMemory', function () { void createPerfMemoryChart(canvas, records); });
    var p = _palette();

    var labels = records.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    var rssData = records.map(function (r) {
      return r.peak_rss_mb ? Math.round(r.peak_rss_mb) : null;
    });

    _charts['perfMemory'] = new Chart<'bar' | 'line'>(canvas, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Peak RSS (MB)', data: rssData, backgroundColor: p.azure },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: p.tick, maxTicksLimit: 10 }, grid: { color: p.grid } },
          y: {
            beginAtZero: true,
            title: { display: true, text: 'MB', color: p.label },
            ticks: { color: p.tick },
            grid: { color: p.grid },
          },
        },
        plugins: {
          legend: { labels: { color: p.label } },
          tooltip: Object.assign({}, p.tooltip, {
            callbacks: {
              label: function (ctx: TooltipItem<'bar' | 'line'>) {
                return ctx.parsed.y + ' MB';
              },
            },
          }),
        },
      },
    });

    return _charts['perfMemory'];
  }

  async function createDrillDownChart(canvas: HTMLCanvasElement | null, compareData: BenchmarkComparison) {
    const Chart = await loadChart();
    _destroy('drilldown');
    if (!canvas || !compareData) return null;
    _track('drilldown', function () { void createDrillDownChart(canvas, compareData); });
    var p = _palette();

    var labels = compareData.runs.map(function (r) {
      return _shortBranch(r.branch) + ' @ ' + (r.short_sha || '');
    });
    const datasets: ChartDataset<'bar' | 'line'>[] = [];

    compareData.entries.forEach(function (entry, i) {
      datasets.push({
        label: entry.entry_id,
        data: entry.values,
        borderColor: p.series[i % p.series.length],
        backgroundColor: 'transparent',
        tension: 0.3,
        pointRadius: 4,
        spanGaps: false,
      });
    });

    _charts['drilldown'] = new Chart<'bar' | 'line'>(canvas, {
      type: 'line',
      data: { labels: labels, datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: p.tick, maxTicksLimit: 10 }, grid: { color: p.grid } },
          y: {
            title: { display: true, text: compareData.metric || 'Value', color: p.label },
            ticks: { color: p.tick },
            grid: { color: p.grid },
          },
        },
        plugins: {
          legend: { labels: { color: p.label } },
          tooltip: Object.assign({}, p.tooltip, {
            callbacks: {
              title: function (items: TooltipItem<'bar' | 'line'>[]) {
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
