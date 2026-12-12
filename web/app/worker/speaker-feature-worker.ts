import { decodeAudio, type AudioInput } from '../application/audio-decode';
import { discardLiveCore, liveCore } from './live-core';
import { speakerFeatures } from './speaker-features';

export interface SpeakerFeatureRequest {
  kind: 'speaker-features';
  id: string;
  audio: AudioInput;
  byteLength: number;
  name: string;
}

export async function handleSpeakerFeatures(data: SpeakerFeatureRequest): Promise<void> {
  try {
    const { samples, sampleRate } = await decodeAudio(
      data.audio,
      data.name,
      data.byteLength,
      liveCore,
      discardLiveCore
    );
    const { frames, features } = speakerFeatures(await liveCore(), samples, sampleRate);
    self.postMessage(
      { kind: 'speaker-features', id: data.id, frames, features },
      { transfer: [features.buffer] }
    );
  } catch (error) {
    if (error instanceof WebAssembly.RuntimeError) discardLiveCore();
    self.postMessage({
      kind: 'speaker-features-error',
      id: data.id,
      message: error instanceof Error ? error.message : String(error),
    });
  }
}
