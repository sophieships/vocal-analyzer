// The analysis and live limits each adapter reports.
import assert from 'node:assert/strict';
import test from 'node:test';
import defaults from '../../web/app/application/catalog.json';
import { createBrowserApplication } from '../../web/app/application/browser';
import { createHttpApplication } from '../../web/app/application/http';
import { setup } from './browser-application-fixture';

test('the installed app reports no analysis limit and a 10-minute live limit', async () => {
  const app = createHttpApplication({
    fetch: async () => new Response(JSON.stringify(defaults.config)),
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => { throw new Error('Unexpected socket'); },
    origin: 'http://localhost:8642', authKey: () => null, authError: () => null,
  });
  const { analysisMaxSeconds, liveMaxSeconds } = await app.getCapabilities();
  assert.deepEqual({ analysisMaxSeconds, liveMaxSeconds }, { analysisMaxSeconds: null, liveMaxSeconds: 600 });
});

test('the browser reports 2 minutes for both analysis and live takes', async () => {
  const { context } = await setup();
  const { analysisMaxSeconds, liveMaxSeconds } = await createBrowserApplication(context).getCapabilities();
  assert.deepEqual({ analysisMaxSeconds, liveMaxSeconds }, { analysisMaxSeconds: 120, liveMaxSeconds: 120 });
});
