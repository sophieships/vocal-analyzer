import type { AudioArtifact } from '../application/operations';
import { readingDeclined } from './studio-notices';

interface ReportStandInHost {
  /** The detail pane, whose top holds the stand-in. */
  pane: HTMLElement;
  /** Asks before the analysis runtime downloads, placing the download's notice with `place`. */
  runtimeAgreed(place: (notice: HTMLElement) => void, signal: AbortSignal): Promise<boolean>;
  /** The saved recording's audio, for Play and Download on a declined reading. */
  recording(sessionId: string): Promise<{ artifact: AudioArtifact; filename: string } | null>;
}

/**
 * What the detail pane shows in place of a report that needs the analysis runtime: a skeleton,
 * a failure, the download's notice, or after "Not now" a way to ask again.
 */
export function createReportStandIn(host: ReportStandInHost) {
  let shown: HTMLElement | null = null;
  // The declined reading's recording, released with the stand-in.
  let audio: AudioArtifact | null = null;

  /** Shows `node` at the top of the reading in place of the report, or with null removes the one shown. */
  function show(node: HTMLElement | null) {
    shown?.querySelector('audio')?.pause();
    shown?.remove();
    shown = node;
    audio?.release();
    audio = null;
    if (!node) return;
    host.pane.prepend(node);
    node.scrollIntoView?.({ block: 'nearest', behavior: 'instant' }); // jsdom has none
  }

  // Showing a saved report runs the analysis runtime, which refreshes its summary from the
  // current targets, so opening a report or a compare on a device without the runtime asks
  // first. The download's notice, and after "Not now" a way to ask again, stand in the detail
  // pane where the report would show; the library stays usable, and a declined recording
  // (`sessionId`) can still be played and downloaded. False when the user declined or the load
  // that asked was left (`signal`).
  async function runtimeAgreed(signal: AbortSignal, askAgain: () => void, sessionId?: string) {
    const agreed = await host.runtimeAgreed((node) => {
      if (!signal.aborted) show(node);
    }, signal);
    if (signal.aborted) return false;
    if (agreed) return true;
    const recording = sessionId ? await host.recording(sessionId).catch(() => null) : null;
    if (signal.aborted) {
      recording?.artifact.release();
      return false;
    }
    show(
      readingDeclined(
        askAgain,
        recording ? { url: recording.artifact.url, filename: recording.filename } : undefined
      )
    );
    audio = recording?.artifact ?? null;
    return false;
  }

  return { show, runtimeAgreed };
}
