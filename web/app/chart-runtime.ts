import type { Chart } from 'chart.js';

declare global {
  interface Window { Chart?: typeof Chart }
}

let loading: Promise<typeof Chart> | undefined;

/**
 * Loads the vendored Chart.js bundle on first use, so that only the page that draws charts
 * downloads and parses it. A failed load is retried on the next call.
 */
export function loadChart(): Promise<typeof Chart> {
  if (window.Chart) return Promise.resolve(window.Chart);
  return loading ??= new Promise<typeof Chart>((resolve, reject) => {
    const script = document.createElement('script');
    const fail = () => {
      loading = undefined;
      script.remove();
      reject(new Error('Chart.js failed to load.'));
    };
    script.addEventListener('load', () => { if (window.Chart) resolve(window.Chart); else fail(); });
    script.addEventListener('error', fail);
    script.setAttribute('src', '/vendor/chart.umd.js');
    document.head.append(script);
  });
}
