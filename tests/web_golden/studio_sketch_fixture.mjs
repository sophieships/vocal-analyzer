// Shared fixtures for the "Hear it" cases in studio_app.mjs: the synthesis
// parameters the fake server answers with, the object-URL recorder, and the
// reader for one row of the sketch panel.

export function sketchParams(kind) {
  return {
    f0_hz: kind === "take" ? 182.4 : 204.8,
    formants_hz: kind === "take" ? [612, 1748, 2700, 3700, 4900] : [693.75, 2081.25, 3468.75, 4856.25, 6243.75],
    bandwidths_hz: [79, 110, 168, 208, 266], oq: kind === "take" ? 0.62 : 0.6, tilt_db: kind === "take" ? 6 : 0,
    ah_db: 0, duration_s: 1.5, provenance: [], vowel: null, measured_slope_db_per_oct: null,
  };
}

export function sketchObjectUrls(window) {
  const urls = { created: [], revoked: [] };
  window.URL.createObjectURL = () => {
    const url = "blob:sketch-" + urls.created.length;
    urls.created.push(url);
    return url;
  };
  window.URL.revokeObjectURL = (url) => { urls.revoked.push(url); };
  return urls;
}

export function sketchRow(panel, key) {
  return Array.from(panel.querySelector(`tr[data-row="${key}"]`).children, (cell) => cell.textContent);
}
