/* AudioWorklet packetizer for realtime microphone capture. */

class MicCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const processorOptions = (options && options.processorOptions) || {};
    const packetDurationMs = Number(processorOptions.packetDurationMs || 20);
    this.packetFrames = Math.max(1, Math.round(sampleRate * packetDurationMs / 1000));
    this.buffer = new Float32Array(this.packetFrames);
    this.offset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || input[0].length === 0) return true;
    const channels = input;
    const frameCount = channels[0].length;

    for (let frame = 0; frame < frameCount; frame += 1) {
      let mixed = 0;
      for (let channel = 0; channel < channels.length; channel += 1) {
        mixed += channels[channel][frame] || 0;
      }
      this.buffer[this.offset] = mixed / channels.length;
      this.offset += 1;

      if (this.offset === this.packetFrames) {
        const packet = this.buffer;
        // The packet's ArrayBuffer must be included in the message data, not
        // only in the transfer list, or the receiver reads `event.data.buffer`
        // as undefined and ends up sending an invalid frame.
        this.port.postMessage(
          {
            type: 'pcm',
            buffer: packet.buffer,
            sampleRate,
            channelCount: 1,
            frameCount: packet.length,
          },
          [packet.buffer]
        );
        this.buffer = new Float32Array(this.packetFrames);
        this.offset = 0;
      }
    }

    return true;
  }
}

registerProcessor('mic-capture-processor', MicCaptureProcessor);
