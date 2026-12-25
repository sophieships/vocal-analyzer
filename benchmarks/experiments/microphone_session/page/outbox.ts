/**
 * The way from the page to the disk. Sound, the browser version's live values and events leave
 * through one queue in that order. An event leaves only after the sound it points at is saved,
 * so a reload never keeps a reading whose sound is missing.
 */
export const PACKET_S = 0.02;
const SEND_MS = 200;
/** Ten seconds per request, so a long wait for the program never makes one that is too large. */
const MAX_PACKETS = 10 / PACKET_S;

export const wait = (ms: number) => new Promise<void>((done) => setTimeout(done, ms));

export async function post(path: string, body: BodyInit): Promise<{ length?: number }> {
  const response = await fetch(path, { method: 'POST', body });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

/** Everything one stream still has to send. Nothing is dropped while the server is away. */
export class Outbox {
  private sound: Float32Array[] = [];
  private soundAt = 0;
  private rows: object[] = [];
  private rowsAt = 0;
  private events: { needs: number; body: string }[] = [];
  private captured = 0;
  private closed = false;
  readonly done: Promise<void>;

  constructor(
    private readonly stream: string,
    private readonly rate: number
  ) {
    this.done = this.run();
  }

  add(samples: Float32Array, live: object): void {
    this.sound.push(samples);
    this.captured += samples.length;
    this.rows.push(live);
  }

  event(type: string, fields: object = {}): void {
    const body = JSON.stringify({ type, stream: this.stream, ...fields });
    this.events.push({ needs: this.captured, body });
  }

  get samples(): number {
    return this.captured;
  }

  get lateS(): number {
    return (this.captured - this.soundAt) / this.rate;
  }

  close(): Promise<void> {
    this.closed = true;
    return this.done;
  }

  private async run(): Promise<void> {
    let pause = SEND_MS;
    for (;;) {
      await wait(pause);
      const last = this.closed;
      try {
        await this.sendEvents();
        await this.sendSound();
        await this.sendRows();
        await this.sendEvents();
        pause = this.sound.length > MAX_PACKETS ? 0 : SEND_MS;
        if (last && !this.sound.length && !this.rows.length && !this.events.length) return;
      } catch {
        pause = Math.min(pause * 2, 5000);
      }
    }
  }

  private async sendEvents(): Promise<void> {
    while (this.events.length && this.events[0].needs <= this.soundAt) {
      await post('/api/event', this.events[0].body);
      this.events.shift();
    }
  }

  private async sendSound(): Promise<void> {
    if (!this.sound.length) return;
    const sent = this.sound.slice(0, MAX_PACKETS);
    const joined = new Float32Array(sent.reduce((sum, part) => sum + part.length, 0));
    let at = 0;
    for (const part of sent) {
      joined.set(part, at);
      at += part.length;
    }
    const { length = 0 } = await post(`/api/audio/${this.stream}?offset=${this.soundAt}`, joined);
    // The reply is the stored length. After a lost reply it already covers this piece.
    const rest = joined.subarray(Math.max(0, length - this.soundAt));
    this.sound.splice(0, sent.length, ...(rest.length ? [rest] : []));
    this.soundAt = length;
  }

  private async sendRows(): Promise<void> {
    if (!this.rows.length) return;
    const body = JSON.stringify(this.rows.slice(0, MAX_PACKETS));
    const { length = 0 } = await post(`/api/live/${this.stream}?offset=${this.rowsAt}`, body);
    this.rows.splice(0, length - this.rowsAt);
    this.rowsAt = length;
  }
}
