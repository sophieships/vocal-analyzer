import type { Chart } from 'chart.js';

let loading: Promise<typeof Chart> | undefined;

/**
 * Loads Chart.js on first use, so that only the page that draws charts downloads and parses it.
 * A failed load is retried on the next call.
 */
export function loadChart(): Promise<typeof Chart> {
  return (loading ??= import('chart.js/auto').then(
    (module) => module.default,
    (error: unknown) => {
      loading = undefined;
      throw error;
    }
  ));
}
