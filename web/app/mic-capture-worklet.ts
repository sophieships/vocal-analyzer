declare const sampleRate: number;
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
  constructor();
}
declare function registerProcessor(name: string, processor: typeof AudioWorkletProcessor): void;

class MicCaptureProcessor extends AudioWorkletProcessor {
  private readonly packetFrames: number;
  private buffer: Float32Array<ArrayBuffer>;
  private offset = 0;
  private sentFrames = 0;
  private sequence = 0;
  private pending = new Set<number>();
  private stopped = false;
  constructor(options?: { processorOptions?: { packetDurationMs?: number } }) {
    super();
    const duration = Number(options?.processorOptions?.packetDurationMs ?? 20);
    this.packetFrames = Math.max(1, Math.round((sampleRate * duration) / 1000));
    this.buffer = new Float32Array(this.packetFrames);
    this.port.onmessage = ({ data }: MessageEvent<unknown>) => {
      if (!data || typeof data !== 'object' || !('type' in data)) return;
      if (data.type === 'ack' && 'sequence' in data && typeof data.sequence === 'number')
        this.pending.delete(data.sequence);
      else if (data.type === 'flush' && !this.stopped) {
        if (this.offset) this.send(this.buffer.slice(0, this.offset));
        this.stopped = true;
        this.port.postMessage({
          type: 'flushed',
          totalFrames: this.sentFrames,
          sequence: this.sequence,
        });
      }
    };
  }
  private send(packet: Float32Array<ArrayBuffer>): void {
    if (this.pending.size >= 32) {
      this.stopped = true;
      this.port.postMessage({
        type: 'capture-error',
        message: 'Microphone capture fell behind. The interrupted recording was not saved.',
      });
      return;
    }
    const sequence = this.sequence++;
    const frameCount = packet.length;
    this.pending.add(sequence);
    this.port.postMessage(
      {
        type: 'pcm',
        buffer: packet.buffer,
        sampleRate,
        channelCount: 1,
        frameCount: packet.length,
        startFrame: this.sentFrames,
        sequence,
      },
      [packet.buffer]
    );
    this.sentFrames += frameCount;
  }
  process(inputs: Float32Array[][]): boolean {
    if (this.stopped) return true;
    const channels = inputs[0];
    if (!channels?.length || !channels[0].length) return true;
    for (let frame = 0; frame < channels[0].length; frame++) {
      let mixed = 0;
      for (const channel of channels) mixed += channel[frame] ?? 0;
      this.buffer[this.offset++] = mixed / channels.length;
      if (this.offset === this.packetFrames) {
        this.send(this.buffer);
        this.buffer = new Float32Array(this.packetFrames);
        this.offset = 0;
        if (this.stopped) break;
      }
    }
    return true;
  }
}
registerProcessor('mic-capture-processor', MicCaptureProcessor);
