// The server documents and page readers test_settings_static.py's Settings harness uses:
// the stub profiles and preferences, the server's preferences merge, and readers for the
// rendered display choices, band inputs and references section.
const { waitFor } = require('./settings-device-fixture.cjs');

const profilesDoc = {
  profiles: [{
    key: 'feminine_reference',
    display_name: 'Feminine reference',
    target_bands: {
      pitch: { low: 165, high: 255 },
      resonance: { low: 1175, high: 1300 },
      expressiveness: { low: 3, high: 6 },
    },
  }, {
    key: 'masculine_reference',
    display_name: 'Masculine reference',
    target_bands: {
      pitch: { low: 90, high: 155 },
      resonance: { low: 990, high: 1100 },
      expressiveness: { low: 3, high: 6 },
    },
  }],
  default_profile: 'feminine_reference',
};
const prefsDoc = {
  target_overrides: {},
  display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
};

// Enrolls "alto" through the form, then deletes the first listed reference,
// reading the list and the status line after each step.
async function driveReferences(window, log) {
  const doc = window.document;
  const names = () => Array.from(doc.querySelectorAll('#reference-list li'))
    .map((row) => row.querySelector('.set-label').textContent);
  const status = () => doc.getElementById('reference-status').textContent;
  const out = { listed: names(), listedStatus: status() };
  doc.querySelector('input[aria-label="Reference name"]').value = 'alto';
  const file = doc.querySelector('input[aria-label="Reference audio"]');
  Object.defineProperty(file, 'files', { configurable: true,
    value: [new window.File(['RIFF'], 'alto.wav', { type: 'audio/wav' })] });
  Array.from(doc.querySelectorAll('button')).find((b) => b.textContent === 'Enroll').click();
  await waitFor(() => status() === 'Reference enrolled.');
  out.enrolled = { names: names(), status: status() };
  doc.querySelector('#reference-list li button').click();
  await waitFor(() => status() === 'Reference deleted.');
  out.deleted = { names: names(), status: status() };
  out.calls = log.referenceCalls;
  return out;
}

// Applies a preferences patch the way the server does: display merges per field, and target
// overrides per metric with null clearing one; other sections are replaced.
function mergePreferences(stored, patch) {
  const { display, target_overrides: overrides, ...rest } = patch;
  Object.assign(stored, rest);
  if (display) stored.display = { ...stored.display, ...display };
  if (overrides) {
    const next = { ...stored.target_overrides };
    for (const [metric, band] of Object.entries(overrides)) {
      if (band === null) delete next[metric];
      else next[metric] = band;
    }
    stored.target_overrides = next;
  }
}

const shownChoice = (doc, a, b) => doc
  .querySelector(`button.on[data-value="${a}"], button.on[data-value="${b}"]`)
  .getAttribute('data-value');
const shownDisplay = (doc) => ({
  resonance_unit: shownChoice(doc, 'vtl_cm', 'dispersion_hz'),
  default_timeline_zoom: shownChoice(doc, 'full', 'phrase'),
});
const bandInputs = (doc) => Object.fromEntries(Array.from(doc.querySelectorAll('input.num'))
  .map((input) => [input.getAttribute('aria-label'), input.value]));

module.exports = { profilesDoc, prefsDoc, driveReferences, mergePreferences, shownDisplay, bandInputs };
