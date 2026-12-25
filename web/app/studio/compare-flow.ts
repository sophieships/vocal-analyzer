import { application } from '../application/bootstrap';
import type { AudioArtifact } from '../application/operations';
import { errorMessage } from '../shared/dom-helpers';
import { compare } from './compare';
import { recordingOf } from './reading';
import { readingPair } from './reading-pair';
import type { createReportStandIn } from './report-stand-in';
import { analyzed, sessionModel } from './session-model';
import { readingSkeleton, type studioNotices } from './studio-notices';

interface CompareFlowHost {
  notices: ReturnType<typeof studioNotices>;
  reportStandIn: ReturnType<typeof createReportStandIn>;
  /** Compare's Close: back to the library. */
  close(this: void): void;
  reference(): string | null;
  chooseSecond(id: string): void;
}

/** What happens next: the pair did not open, or the person asked to analyze one side again. */
interface CompareEvents {
  failed(): void;
  reanalyze(this: void, id: string): void;
}

/** Opening two recordings side by side at #recordings/<a>/vs/<b>, until the comparison is left. */
export function compareFlow(host: CompareFlowHost) {
  const { notices, reportStandIn } = host;
  let artifacts: AudioArtifact[] = [];

  function releaseAudio() {
    for (const artifact of artifacts) artifact.release();
    artifacts = [];
  }

  // Loads the pair under `signal`; leaving the comparison aborts it, which tears the view down.
  async function open(aId: string, bId: string, signal: AbortSignal, events: CompareEvents) {
    function chooseAnother() {
      const reference = host.reference();
      if (reference !== aId && reference !== bId) return false;
      host.chooseSecond(aId === reference ? bId : aId);
      return true;
    }
    signal.addEventListener(
      'abort',
      () => {
        compare.clear();
        releaseAudio();
      },
      { once: true }
    );
    reportStandIn.show(readingSkeleton('the comparison'));

    let a;
    let b;
    let samePassage = true;
    try {
      [a, b] = await Promise.all([application.getSession(aId), application.getSession(bId)]);
      if (a.record_id && b.record_id) {
        const { items } = await application.listPracticeRecords();
        samePassage = readingPair(items)(a, b);
      }
    } catch (err) {
      if (signal.aborted) return;
      if (!chooseAnother()) events.failed();
      notices.problem("Couldn't open the comparison", errorMessage(err));
      return;
    }
    if (signal.aborted) return;
    if (!samePassage) {
      if (!chooseAnother()) host.close();
      notices.problem(
        'Reading passages differ',
        'Select two takes that used the same reading passage.'
      );
      return;
    }
    if (!analyzed(a) || !analyzed(b)) {
      if (!chooseAnother()) events.failed();
      notices.olderComparison(recordingOf(analyzed(a) ? b : a).name);
      return;
    }
    const resolved = await Promise.allSettled([
      a.has_audio ? application.sessionAudio(aId) : null,
      b.has_audio ? application.sessionAudio(bId) : null,
    ]);
    const failed = resolved.find((result) => result.status === 'rejected');
    const loaded = resolved.map((result) => (result.status === 'fulfilled' ? result.value : null));
    if (failed || signal.aborted) {
      for (const artifact of loaded) artifact?.release();
      if (failed && !signal.aborted) {
        if (!chooseAnother()) events.failed();
        notices.problem("Couldn't load the audio", errorMessage(failed.reason));
      }
      return;
    }
    artifacts = loaded.filter((artifact): artifact is AudioArtifact => artifact !== null);
    reportStandIn.show(null);
    compare.render({
      a: sessionModel(aId, a, loaded[0]),
      b: sessionModel(bId, b, loaded[1]),
      reference: host.reference(),
      targets: b.result.targets || a.result.targets,
      margins: b.result.near_margins || a.result.near_margins,
      tolerances: b.result.band_edge_tolerances,
      onClose: host.close,
      onReanalyze: events.reanalyze,
    });
  }

  return { open, releaseAudio };
}
