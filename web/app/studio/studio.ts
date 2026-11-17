import {prefs as P, resonanceUnit} from '../prefs';
import type {AnalysisReport, DocsLinks} from '../application/generated';
import type {StudioReport} from './types';
import {canReanalyze, clearReading, hideReanalyze, renderReading, setReanalyze, setReadingHandlers, type Recording, type ReadingHandlers} from './reading';
import {dropMeasurements, openMeasurements, renderMeasurements, setMeasurementsHeader} from './measurements';
/*
 * Studio results renderer. From one analysis result it renders the reading's top into
 * #studio-top (reading.ts: headline, hero band-scales) and the All measurements page into
 * #studio-measurements (measurements.ts), which the reading's All measurements button opens.
 *
 * Resonance is led by formant dispersion in Hz (canonical default), VTL is
 * "derived from dispersion", and F1/F2/F3 are detail — matching the metric
 * policy (§4). DOM is built with createElement/textContent (security hook).
 * The branchy pure logic lives in studio-logic.ts so it is unit-testable without a DOM.
 */

  // ── public entry point ─────────────────────────────────────────────────────
  // The last result and the unit it was rendered with, so a Settings change on another surface
  // or the arrival of the guide's links re-render it.
  var lastResult: StudioReport | null = null;
  var lastResonanceUnit: string | null = null;
  // The open recording's name and date, from the session the reading was loaded from.
  var recording: Recording | null = null;

  // A resonance-unit flip (Settings display pref) re-renders this take live so
  // the hero scale swaps between dispersion Hz and VTL cm without a reload. Guard
  // on the unit changing so the shared prefs notification (which also fires
  // for unrelated prefs) can't loop or double-render.
  P.subscribe(function () {
    if (!lastResult) return;
    if (resonanceUnit() === lastResonanceUnit) return;
    renderStudio(lastResult);
  });

  export function renderStudio(input: AnalysisReport) {
    const result = input as StudioReport;
    lastResult = result;
    lastResonanceUnit = resonanceUnit();
    const reading = { result: result, recording: recording, resonanceUnit: lastResonanceUnit, docsLinks: docsLinks };
    const top = document.getElementById("studio-top");
    if (top) renderReading(top, document.getElementById("studio-end"), reading);
    renderMeasurements({ ...reading, notice: function (title, caption) { onStatus?.(title, caption); } });
  }

  export function clearStudio() {
    lastResult = null;
    lastResonanceUnit = null;
    recording = null;
    dropMeasurements();
    clearReading(document.getElementById("studio-top"), document.getElementById("studio-end"));
    document.getElementById("studio-measurements")?.replaceChildren();
  }

  // The user guide's page for each metric key (application.getDocsLinks).
  // Until it arrives the explanations render without a Read more link; its
  // arrival re-renders the take on screen.
  var docsLinks: DocsLinks = {};
  function setDocsLinks(links: DocsLinks) {
    docsLinks = links;
    if (lastResult) renderStudio(lastResult);
  }

  /** Names the recording the next render reads; clearStudio forgets it. */
  function setRecording(next: Recording | null) { recording = next; }

  let onStatus: ((title: string, caption: string) => void) | undefined;
  function setHandlers(next: Omit<ReadingHandlers, 'measurements'> & { status(title: string, caption: string): void }) {
    onStatus = next.status;
    setMeasurementsHeader(next.header);
    setReadingHandlers({ ...next, measurements: openMeasurements });
  }

  export const studio = { render: renderStudio, clear: clearStudio, setHandlers, setDocsLinks, setRecording, setReanalyze, hideReanalyze, canReanalyze };
