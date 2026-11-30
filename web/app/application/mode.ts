const configuredMode: unknown = import.meta.env?.VITE_APPLICATION_MODE ?? 'http';
if (configuredMode !== 'http' && configuredMode !== 'browser')
  throw new Error('VITE_APPLICATION_MODE must be http or browser.');
/** The build: `http` talks to the installed program that serves the page; `browser` runs everything in this browser. */
export const applicationMode: 'http' | 'browser' = configuredMode;
