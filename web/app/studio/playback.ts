/*
 * A reading's playback (STUDIO.md, Reading items 1, 4 and 5): the audio, the Player transport,
 * the timeline and the transcript rows kept to one time, and the unit they form on screen
 * (reading-unit.ts). app.ts shows a report's parts through show(), attaches a recording's audio
 * and detaches it when the reading closes or the audio is missing.
 */
import {AudioController} from './audio';
import {player} from '../components/player';
import {clock} from '../recordings-format';
import {bindReadingUnit} from './reading-unit';
import {seekTimeFromKey} from './scrub-logic';
import {TimelineRenderer} from './timeline';
import {renderTimelineSection} from './timeline-section';
import {TranscriptRows} from './transcript-rows';
import {transcriptRows} from './transcript-rows-logic';
import type {AudioArtifact} from '../application/operations';
import type {AnalysisReport} from '../application/contracts';
import {errorMessage} from '../shared/dom-helpers';

export interface PlaybackHosts {
  /** The Player's place under the timeline: `#studio-player`. */
  player: HTMLElement;
  /** The Timeline section: `#timeline-container`, its canvas inside. */
  timeline: HTMLElement;
  transcript: HTMLElement;
  /** A notice when the recording would not play. */
  problem(title: string, detail: string): void;
}

export function createPlayback(hosts: PlaybackHosts) {
  const audio = new AudioController();
  let artifact: AudioArtifact | null = null;
  const transport = player({
    clock: seconds => clock(seconds) ?? '0:00',
    keyTime: seekTimeFromKey,
    onToggle() {
      audio.toggle().then(playing => {
        transport.setPlaying(playing);
      }, err => {
        transport.setPlaying(false);
        hosts.problem('Couldn\'t play the recording', errorMessage(err));
      });
    },
    onSpeed() { transport.setSpeed(audio.cycleSpeed()); },
    onSeek: seekTo,
    ids: true,
  });
  hosts.player.appendChild(transport.root);
  const canvas = hosts.timeline.querySelector('canvas')!;
  const timeline = new TimelineRenderer(canvas);
  const transcript = new TranscriptRows(hosts.transcript);
  const unit = bindReadingUnit({transcript: hosts.transcript, timeline: hosts.timeline, player: transport.root, canvas}, timeline);

  function syncTime() {
    transport.setTime(audio.currentTime, audio.duration);
  }
  function seekTo(time: number) {
    audio.seek(time);
    timeline.setCursorTime(time);
    transcript.update(time);
    syncTime();
  }
  audio.onTimeUpdate(time => {
    timeline.setCursorTime(time);
    transcript.update(time);
    syncTime();
  });
  audio.onEnded(() => {
    transport.setPlaying(false);
    syncTime();
  });
  timeline.onSeek(seekTo);
  transcript.onSeek(seekTo);

  /**
   * Shows a report's timeline, transcript rows and waveform, and sizes the unit they form. Returns
   * the warnings for the parts it could not show; a part that failed is hidden.
   */
  function show(result: AnalysisReport) {
    const warnings: string[] = [];
    hosts.player.classList.remove('hidden');
    hosts.timeline.classList.remove('hidden');
    try {
      if (!result.timeline) throw new Error('No timeline data.');
      timeline.setData(result.timeline, result.ranges ?? {}, result.targets ?? {}, transcriptRows(result));
      renderTimelineSection(hosts.timeline, timeline);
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
    hosts.player.classList.add('hidden');
    hosts.timeline.classList.add('hidden');
    transcript.clear();
  }

  /** Stops and lets go of the recording's audio; the transport reads "No audio". */
  function detach() {
    audio.pause();
    artifact?.release();
    artifact = null;
    transport.setAudio(false);
  }
  /** Loads the recording's audio in place of the one before. A load that fails leaves nothing attached. */
  async function attach(next: AudioArtifact) {
    audio.pause();
    artifact?.release();
    artifact = next;
    try {
      await audio.load(next.url);
    } catch (err) {
      detach();
      throw err;
    }
    transport.setAudio(true);
    // The duration is known only now; the transport's total read 0:00 until the first seek.
    syncTime();
  }
  /** Lets go of the audio's URL when the page unloads. */
  function release() { artifact?.release(); }

  return {audio, transport, timeline, transcript, show, hide, seekTo, syncTime, attach, detach, release};
}
