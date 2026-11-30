// What the Recordings library harnesses share (studio_library_states.mjs and
// studio_library_select.mjs): the page clock fixed at Wednesday 14 Oct 2026, 12:00 UTC, four
// recordings across this week, last week, September and last December, and the readers.

import { boot } from './studio_app_harness.mjs';
import { summary } from './studio_app_fixture.mjs';

export const NOW = Date.UTC(2026, 9, 14, 12);
// Boots the shell at `hash` with the clock fixed; `wide` gives it a 1280 px viewport's media queries.
export const at = (server, hash = 'recordings', wide = false) =>
  boot(server, {}, hash, { now: NOW, wide });

export const library = (doc) => doc.getElementById('studio-library');
export const text = (node) => (node ? node.textContent : null);
export const visible = (node) => {
  for (let at = node; at && at.nodeType === 1; at = at.parentElement) if (at.hidden) return false;
  return true;
};
export const buttonNamed = (doc, label) =>
  [...library(doc).querySelectorAll('button')].find((b) => b.textContent === label && visible(b));
export const headings = (doc) =>
  [...library(doc).querySelectorAll('.va-week__heading')].map((h) => h.textContent);
export const rowNames = (doc) =>
  [...library(doc).querySelectorAll('.va-row')].map((r) => text(r.querySelector('.va-row__name')));
export const noticeTitles = (doc) =>
  [...library(doc).querySelectorAll('.va-library__notices .va-notice__title')].map(text);

export const FOUR = {
  items: [
    {
      ...summary('s1', '2026-10-13T09:00:00Z'),
      label: 'Harbour reading',
      duration_seconds: 24,
      headlines: { f0: 186.4 },
    },
    {
      ...summary('s2', '2026-10-07T09:00:00Z'),
      filename: 'reading-week-6.wav',
      duration_seconds: 65,
      headlines: { f0: 150 },
    },
    {
      ...summary('s3', '2026-09-20T09:00:00Z'),
      label: 'A very long label that names the room, the microphone and the hour of the take',
      headlines: {},
    },
    {
      ...summary('s4', '2025-12-30T09:00:00Z'),
      filename: 'realtime-session.wav',
      headlines: { f0: 201.6 },
    },
  ],
};
