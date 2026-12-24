/*
 * A reading's playback (STUDIO.md, Reading items 1, 4 and 5): the audio, the Player transport,
 * the timeline and the transcript rows kept to one time, the unit they form on screen
 * (reading-unit.ts), Loop phrase (phrase-loop.ts) and the page's transport keys
 * (transport-keys.ts). app.ts shows a report's parts through show(), attaches a recording's audio
 * and detaches it when the reading closes or the audio is missing.
 */
import { AudioController } from './audio';
import { player } from '../components/player';
import { clock } from '../recordings-format';
import { phraseLoop } from './phrase-loop';
import { bindReadingUnit } from './reading-unit';
import { seekTimeFromKey } from './scrub-logic';
import { bindTransportKeys } from './transport-keys';
import { TimelineRenderer } from './timeline';
import { renderTimelineSection } from './timeline-section';
import { TranscriptRows } from './transcript-rows';
import type { AudioArtifact } from '../application/operations';
import type { AnalysisReport } from '../application/contracts';
import { errorMessage } from '../shared/dom-helpers';

export interface PlaybackHosts {
  /** The Player's place under the timeline: `#studio-player`. */
  player: HTMLElement;
  /** The Timeline section: `#timeline-container`, its canvas inside. */
  timeline: HTMLElement;
  transcript: HTMLElement;
  /** A notice when the recording would not play. */
  problem(title: string, detail: string): void;
  /** Whether the reading shows: Space and the arrow keys act only then. */
  isActive(this: void): boolean;
}

export function createPlayback(hosts: PlaybackHosts) {
  const audio = new AudioController();
  let artifact: AudioArtifact | null = null;
  let reportDuration = 0;
  /** Where a seek made before the audio's duration is known starts it. */
  let pendingSeek: number | null = null;
  const transport = player({
    clock: (seconds) => clock(seconds) ?? '0:00',
    keyTime: seekTimeFromKey,
    onToggle() {
      audio.toggle().catch(failed);
    },
    onSpeed() {
      transport.setSpeed(audio.cycleSpeed());
    },
    onSeek: seekTo,
    onLoop() {
      loop.toggle();
    },
    ids: true,
    seekWithoutAudio: true,
  });
  let rows = false;
  const loop = phraseLoop(audio, (on) => transport.setLoop(on, rows));
  hosts.player.appendChild(transport.root);
  const canvas = hosts.timeline.querySelector('canvas')!;
  const timeline = new TimelineRenderer(canvas);
  const transcript = new TranscriptRows(hosts.transcript);
  const unit = bindReadingUnit(
    { transcript: hosts.transcript, timeline: hosts.timeline, player: hosts.player, canvas },
    timeline
  );

  const hasAudioTime = () => artifact !== null && audio.duration > 0;
  const playbackTime = {
    get currentTime() {
      if (hasAudioTime()) return audio.currentTime;
      return reportDuration ? timeline.cursorTime : 0;
    },
    get duration() {
      return hasAudioTime() ? audio.duration : reportDuration;
    },
  };
  function syncTime() {
    transport.setTime(playbackTime.currentTime, playbackTime.duration);
  }
  function setPlaying(playing: boolean) {
    transport.setPlaying(playing);
    transcript.setPlaying(playing);
  }
  // A play() that a pause interrupted rejects with AbortError; the pause already showed.
  function failed(err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return;
    setPlaying(false);
    hosts.problem("Couldn't play the recording", errorMessage(err));
  }
  function play() {
    if (!audio.playing) audio.play().catch(failed);
  }
  /** A seek the person made: the loop moves to the row there and the transcript follows again. */
  function seekTo(time: number) {
    if (hasAudioTime()) {
      pendingSeek = null;
      loop.seeking(time);
      audio.seek(time);
    } else pendingSeek = time;
    timeline.setCursorTime(time);
    transcript.update(time, true);
    syncTime();
  }
  audio.onTimeUpdate((time) => {
    // Until the pending seek is applied, the element still plays from 0.
    if (pendingSeek !== null) return;
    // Past the loop's end it seeks to its start, whose own update draws the new time.
    if (loop.tick(time)) return;
    timeline.setCursorTime(time);
    transcript.update(time);
    syncTime();
  });
  audio.onPlayingChange(setPlaying);
  audio.onEnded(() => {
    if (loop.ended()) {
      audio.play().catch(failed);
      return;
    }
    setPlaying(false);
    syncTime();
  });
  timeline.onSeek(seekTo);
  transcript.onSeek((time, andPlay) => {
    seekTo(time);
    if (andPlay) play();
  });
  transcript.onRows((next) => {
    timeline.setRows(next);
    rows = next.length > 0;
    loop.setRows(next);
    transport.setLoop(loop.range !== null, rows);
  });
  transcript.setFollowBand(() => unit.followBand());
  bindTransportKeys(hosts.isActive, transport.toggle, playbackTime, seekTo);

  /**
   * Shows a report's timeline, transcript rows and waveform, and sizes the unit they form. Returns
   * the warnings for the parts it could not show; a part that failed is hidden.
   */
  function show(result: AnalysisReport) {
    const warnings: string[] = [];
    pendingSeek = null;
    reportDuration = 0;
    hosts.player.classList.remove('hidden');
    hosts.timeline.classList.remove('hidden');
    try {
      if (!result.timeline) throw new Error('No timeline data.');
      timeline.setData(
        result.timeline,
        result.resonance_f1_f3?.series ?? null,
        result.ranges ?? {},
        result.targets ?? {}
      );
      renderTimelineSection(hosts.timeline, timeline);
      reportDuration = timeline.duration;
    } catch (err) {
      hosts.timeline.classList.add('hidden');
      warnings.push('Timeline unavailable: ' + errorMessage(err));
    }
    transport.setWaveform(result.timeline?.waveform_samples ?? null);
    try {
      transcript.setData(result);
    } catch (err) {
      transcript.clear();
      warnings.push('Transcript unavailable: ' + errorMessage(err));
    }
    unit.fit();
    syncTime();
    return warnings;
  }
  /** Hides the parts when the reading closes. */
  function hide() {
    loop.off();
    reportDuration = 0;
    hosts.player.classList.add('hidden');
    hosts.timeline.classList.add('hidden');
    transcript.clear();
  }

  /** Stops and lets go of the recording's audio; the transport reads "No audio". */
  function detach() {
    if (artifact) audio.unload();
    loop.off();
    artifact?.release();
    artifact = null;
    transport.setAudio(false);
    transcript.setPlaying(false);
    syncTime();
  }
  /**
   * Loads the recording's audio in place of the one before, until `signal` aborts. A load that
   * fails leaves nothing attached; one that another attach replaced attaches nothing.
   */
  async function attach(next: AudioArtifact, signal: AbortSignal) {
    audio.pause();
    loop.off();
    transcript.setPlaying(false);
    artifact?.release();
    artifact = next;
    signal.addEventListener(
      'abort',
      () => {
        if (artifact === next) detach();
      },
      { once: true }
    );
    try {
      await audio.load(next.url);
    } catch (err) {
      if (artifact === next) detach();
      throw err;
    }
    if (artifact !== next) return;
    transport.setAudio(true);
    const start = pendingSeek;
    pendingSeek = null;
    if (start !== null) audio.seek(start);
    syncTime();
  }
  /** Lets go of the audio's URL when the page unloads. */
  function release() {
    artifact?.release();
  }

  return {
    audio,
    transport,
    timeline,
    transcript,
    show,
    hide,
    seekTo,
    syncTime,
    attach,
    detach,
    release,
  };
}
