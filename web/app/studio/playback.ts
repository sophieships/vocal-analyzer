/*
 * A reading's playback (STUDIO.md, Reading items 1 and 4): the audio, the Player transport,
 * the timeline and the transcript rows kept to one time. app.ts attaches a recording's audio
 * and detaches it when the reading closes or the audio is missing; the parts stay for the
 * reading's data.
 */
import {AudioController} from './audio';
import {player} from '../components/player';
import {clock} from '../recordings-format';
import {seekTimeFromKey} from './scrub-logic';
import {TimelineRenderer} from './timeline';
import {TranscriptRows} from './transcript-rows';
import type {AudioArtifact} from '../application/operations';
import {errorMessage} from '../shared/dom-helpers';

export interface PlaybackHosts {
  /** The Player's place: `#studio-player`. */
  player: HTMLElement;
  canvas: HTMLCanvasElement;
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
  const timeline = new TimelineRenderer(hosts.canvas);
  const transcript = new TranscriptRows(hosts.transcript);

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
  }
  /** Lets go of the audio's URL when the page unloads. */
  function release() { artifact?.release(); }

  return {audio, transport, timeline, transcript, seekTo, syncTime, attach, detach, release};
}
