import {application} from '../application/bootstrap';
import type {AudioArtifact} from '../application/operations';
import {errorMessage} from '../shared/dom-helpers';
import {compare} from './compare';
import * as compareLogic from './compare-logic';
import {recordingOf} from './reading';
import type {createReportStandIn} from './report-stand-in';
import {analyzed, sessionModel} from './session-model';
import {readingSkeleton, type studioNotices} from './studio-notices';

interface CompareFlowHost {
  notices: ReturnType<typeof studioNotices>;
  reportStandIn: ReturnType<typeof createReportStandIn>;
  /** Starts a load that supersedes the one in progress and returns its token. */
  newLoad(): number;
  /** True while the load `loadToken` is still the latest. */
  current(loadToken: number): boolean;
  /** Leaves the open reading or followed job and hides the reading while the pair loads. */
  leaveReading(): void;
  /** Hides the reading and shows the library, after a pair that did not open. */
  showLibrary(): void;
  /** Compare's Close: back to the library. */
  close(): void;
  /** Analyzes one side again; `then` runs with the new job's id when it finishes. */
  rerun(sessionId: string, then: (jobId: string) => void): void;
}

/** Opening two recordings side by side at #studio/compare/<a>/<b>, and leaving the comparison. */
export function compareFlow(host: CompareFlowHost) {
  const {notices, reportStandIn} = host;
  let shown: {aId: string; bId: string} | null = null;
  let artifacts: AudioArtifact[] = [];

  function releaseAudio() {
    for (const artifact of artifacts) artifact.release();
    artifacts = [];
  }

  /** Tears down an open or loading comparison; true when there was one. */
  function exit() {
    const wasActive = !!shown || compare.isActive();
    if (wasActive) host.newLoad();
    shown = null;
    compare.clear();
    releaseAudio();
    return wasActive;
  }

  function unopened() {
    shown = null;
    host.showLibrary();
  }

  async function open(aId: string, bId: string) {
    if (shown && shown.aId === aId && shown.bId === bId && compare.isActive()) return;
    exit();
    const loadToken = host.newLoad();
    host.leaveReading();
    if (!await reportStandIn.runtimeAgreed(loadToken, () => open(aId, bId))) return;
    shown = {aId, bId};
    reportStandIn.show(readingSkeleton('the comparison'));

    let a;
    let b;
    try {
      [a, b] = await Promise.all([application.getSession(aId), application.getSession(bId)]);
    } catch (err) {
      if (!host.current(loadToken)) return; // superseded
      unopened();
      notices.problem('Couldn\'t open the comparison', errorMessage(err));
      return;
    }
    if (!host.current(loadToken)) return; // superseded
    if (!analyzed(a) || !analyzed(b)) {
      unopened();
      notices.olderComparison(recordingOf(analyzed(a) ? b : a).name);
      return;
    }
    const resolved = await Promise.allSettled([a.has_audio ? application.sessionAudio(aId) : null, b.has_audio ? application.sessionAudio(bId) : null]);
    const failed = resolved.find(result => result.status === 'rejected');
    const loaded = resolved.map(result => result.status === 'fulfilled' ? result.value : null);
    if (failed || !host.current(loadToken)) {
      for (const artifact of loaded) artifact?.release();
      if (failed && host.current(loadToken)) {
        unopened();
        notices.problem('Couldn\'t load the audio', errorMessage(failed.reason));
      }
      return;
    }
    artifacts = loaded.filter((artifact): artifact is AudioArtifact => artifact !== null);
    reportStandIn.show(null);
    compare.render({
      a: sessionModel(aId, a, loaded[0]),
      b: sessionModel(bId, b, loaded[1]),
      targets: b.result.targets || a.result.targets, margins: b.result.near_margins || a.result.near_margins,
      onClose: host.close,
      onReanalyze: id => host.rerun(id, jobId => {
        if (compare.isActive()) window.location.hash = compareLogic.compareArg(jobId, id === aId ? bId : aId);
      }),
    });
  }

  return {open, exit, releaseAudio};
}
