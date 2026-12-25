/**
 * The session page: one uninterrupted capture per block, one card at a time and no numbers.
 */
import * as L from '../../../../web/app/practice-logic';
import { loadVocalCore, type VocalCore } from '../../../../web/vocal-core/vocal-core';
import { Outbox, PACKET_S, post, wait } from './outbox';

interface Card {
  card: string;
  pair: string;
  block: number;
  title: string;
  instruction: string;
  passage: string;
}
interface State {
  level: string;
  live_config: Record<string, unknown>;
  cards: Card[];
  kept: string[];
  next: string | null;
  block: number | null;
  streams: string[];
}
interface Packet {
  frame: {
    voiced: boolean;
    f0_hz: number | null;
    rms_dbfs: number | null;
    clipping_fraction: number;
  };
  resonance: { formant_dispersion_hz: number | null } | null;
  resonance_scale: { scale: number | null; confidence: string } | null;
}
interface Level {
  db: number;
  clipped: number;
}

const QUIET_MS = 2000;
const PREVIEW_MS = 2000;
const HOLD_MS = 4000;
const SILENT_DB = -80;
const QUIET_DB = -45;
const MIN_ABOVE_ROOM_DB = 20;
const MAX_CLIPPED = 0.001;
const LATE_S = 3;
const STALLED_S = 2;

const stage = document.getElementById('stage')!;
const warning = document.getElementById('warning')!;
const progress = document.getElementById('progress')!;

function line(tag: string, text: string, className = ''): HTMLElement {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text: string, press: () => void, main = false): HTMLButtonElement {
  const node = document.createElement('button');
  node.type = 'button';
  node.textContent = text;
  if (main) node.className = 'main';
  node.addEventListener('click', press);
  return node;
}

function show(...nodes: HTMLElement[]): void {
  stage.replaceChildren(...nodes);
}

function row(...nodes: HTMLElement[]): HTMLElement {
  const node = line('div', '', 'row');
  node.append(...nodes);
  return node;
}

function warn(text: string): void {
  if (warning.textContent !== text) warning.textContent = text;
}

const loadState = async (): Promise<State> => (await fetch('/api/state')).json();

/** One uninterrupted capture, measured as the browser version of the app does it. */
class Capture {
  readonly levels: Level[] = [];
  readonly outbox: Outbox;
  private readonly live: ReturnType<VocalCore['createLiveSession']>;
  private readonly gate = L.createVoicingGate(2);
  private readonly gauge = L.createRollingEstimate({ maxAgeMs: 3000, minSamples: 5 });
  private voicedS = 0;
  private packets = 0;
  private lastPacketMs = performance.now();

  constructor(
    core: VocalCore,
    config: Record<string, unknown>,
    private readonly context: AudioContext,
    private readonly track: MediaStreamTrack,
    private readonly worklet: AudioWorkletNode,
    stream: string,
    block: number,
    lost: (reason: string) => void
  ) {
    const rate = context.sampleRate;
    this.live = core.createLiveSession(JSON.stringify({ ...config, sample_rate_hz: rate }));
    this.outbox = new Outbox(stream, rate);
    const { sampleRate, channelCount, echoCancellation, noiseSuppression, autoGainControl } =
      track.getSettings();
    this.outbox.event('stream_start', {
      block,
      sample_rate_hz: rate,
      settings: { sampleRate, channelCount, echoCancellation, noiseSuppression, autoGainControl },
    });
    worklet.port.onmessage = ({ data }) => {
      if (data.type === 'capture-error') lost('This computer fell behind and sound was lost.');
      if (data.type !== 'pcm') return;
      worklet.port.postMessage({ type: 'ack', sequence: data.sequence });
      this.accept(new Float32Array(data.buffer));
    };
    track.onended = () => lost('The microphone was disconnected.');
    track.onmute = () => lost('The microphone was muted by the computer.');
    context.onstatechange = () => {
      if (context.state !== 'running') lost('The computer paused the microphone.');
    };
  }

  get automaticGain(): boolean {
    return this.track.getSettings().autoGainControl === true;
  }

  /** Seconds since the last packet. A computer can stop sending sound without an error. */
  get quietS(): number {
    return (performance.now() - this.lastPacketMs) / 1000;
  }

  private accept(samples: Float32Array): void {
    this.lastPacketMs = performance.now();
    const pcm = new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
    const meta = JSON.stringify({ timestamp_s: this.packets * PACKET_S });
    this.packets += 1;
    let packet: Packet;
    try {
      [packet] = JSON.parse(this.live.acceptPcmJson(pcm, meta));
    } catch {
      // The core can refuse one packet. The sound still has to be saved.
      const peak = samples.reduce((most, value) => Math.max(most, Math.abs(value)), 0);
      this.levels.push({ db: 20 * Math.log10(peak + 1e-6), clipped: 0 });
      this.outbox.add(samples, { sample: this.outbox.samples + samples.length, failed: true });
      return;
    }
    const { frame } = packet;
    const raw = packet.resonance?.formant_dispersion_hz ?? null;
    const voiced = this.gate.accept(frame.voiced);
    if (voiced) this.voicedS += PACKET_S;
    const view = this.gauge.update(this.voicedS * 1000, voiced ? raw : null);
    this.levels.push({ db: frame.rms_dbfs ?? -120, clipped: frame.clipping_fraction });
    this.outbox.add(samples, {
      sample: this.outbox.samples + samples.length,
      voiced: frame.voiced,
      f0_hz: frame.f0_hz,
      rms_dbfs: frame.rms_dbfs,
      gauge_hz: raw,
      gauge_shown: view.stable ? view.value : null,
      scale: packet.resonance_scale?.scale ?? null,
      scale_confidence: packet.resonance_scale?.confidence ?? null,
    });
  }

  async stop(): Promise<void> {
    this.track.onended = this.track.onmute = this.context.onstatechange = null;
    this.worklet.port.onmessage = null;
    this.track.stop();
    this.live.free();
    this.outbox.event('stream_end', { samples: this.outbox.samples });
    await Promise.all([this.context.close(), this.outbox.close()]);
  }
}

async function openCapture(
  core: VocalCore,
  state: State,
  block: number,
  lost: (reason: string) => void
): Promise<Capture> {
  const media = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: false,
      noiseSuppression: false,
      autoGainControl: false,
    },
  });
  const context = new AudioContext();
  await context.audioWorklet.addModule('/capture.js');
  await context.resume();
  const worklet = new AudioWorkletNode(context, 'mic-capture-processor', {
    processorOptions: { packetDurationMs: PACKET_S * 1000 },
  });
  // The graph runs only when it reaches the output. A gain of zero keeps it silent.
  const mute = new GainNode(context, { gain: 0 });
  context
    .createMediaStreamSource(media)
    .connect(worklet)
    .connect(mute)
    .connect(context.destination);
  const earlier = state.streams.filter((name) => name.startsWith(`block-${block}-`)).length;
  const name = `block-${block}-${earlier + 1}`;
  const [track] = media.getAudioTracks();
  return new Capture(core, state.live_config, context, track, worklet, name, block, lost);
}

const quantile = (levels: Level[], share: number) =>
  levels.map((level) => level.db).sort((a, b) => a - b)[Math.floor(share * (levels.length - 1))];

/** What the level sentence shows to be wrong, in words the speaker can act on. */
function soundProblems(capture: Capture, room: Level[], speech: Level[]): string[] {
  const problems: string[] = [];
  const spoken = quantile(speech, 0.7);
  const clipped = speech.reduce((sum, level) => sum + level.clipped, 0) / speech.length;
  if (spoken < SILENT_DB) problems.push('The microphone is silent. Check which one is in use.');
  else if (spoken < QUIET_DB) problems.push('You are too quiet. Move the microphone closer.');
  else if (spoken - quantile(room, 0.5) < MIN_ABOVE_ROOM_DB)
    problems.push('The room is too loud. Turn off fans or move the microphone closer.');
  if (clipped > MAX_CLIPPED) problems.push('The sound is distorted. Move the microphone away.');
  if (capture.automaticGain)
    problems.push(
      'Automatic volume is on. Turn it off in the sound settings, or use another microphone.'
    );
  return problems;
}

type Step = 'done' | 'again' | 'back';

class Block {
  private stopped = false;
  private leave: ((step: Step) => void) | null = null;
  private watch = 0;

  constructor(
    private readonly capture: Capture,
    private readonly state: State,
    private readonly cards: Card[],
    private readonly lost: (reason: string) => void
  ) {}

  /** Ends the block early, because the capture did. */
  halt(): void {
    this.stopped = true;
    this.leave?.('again');
  }

  async run(): Promise<boolean> {
    this.watch = window.setInterval(() => this.check(), 500);
    try {
      if (await this.level()) await this.read();
    } finally {
      clearInterval(this.watch);
    }
    return !this.stopped;
  }

  private check(): void {
    if (!this.stopped && this.capture.quietS > STALLED_S)
      return this.lost('The microphone stopped sending sound.');
    const recent = this.capture.levels.slice(-3 / PACKET_S);
    const clipped = recent.reduce((sum, level) => sum + level.clipped, 0) / (recent.length || 1);
    if (this.capture.outbox.lateS > LATE_S)
      warn('Sound is not being saved. Keep this page open and check that the program still runs.');
    else if (recent.length >= 3 / PACKET_S && recent.every((level) => level.db < SILENT_DB))
      warn('The microphone is silent.');
    else if (clipped > 10 * MAX_CLIPPED)
      warn('The sound is distorted. Move the microphone away and read this one again.');
    else if (this.leave) warn('');
  }

  private async level(): Promise<boolean> {
    for (let attempt = 1; !this.stopped; attempt++) {
      progress.textContent = `Block ${this.cards[0].block} of 4`;
      show(line('h1', 'Stay quiet'), line('p', 'Two seconds, to hear the room.'));
      const roomAt = this.capture.levels.length;
      await wait(QUIET_MS);
      if (this.stopped) return false;
      const speechAt = this.capture.levels.length;
      const start = this.capture.outbox.samples;
      await this.ask(
        [
          line('h1', 'USUAL VOICE'),
          line('p', 'Read this sentence, then press Done.'),
          line('p', this.state.level, 'passage'),
        ],
        1500
      );
      if (this.stopped) return false;
      const { levels, outbox } = this.capture;
      const problems = soundProblems(
        this.capture,
        levels.slice(roomAt, speechAt),
        levels.slice(speechAt)
      );
      outbox.event('level', { start, end: outbox.samples, warnings: problems });
      if (!problems.length) return true;
      warn(problems.join(' '));
      const goOn = await new Promise<boolean>((choose) => {
        this.leave = () => choose(false);
        const buttons = [button('Read the sentence again', () => choose(false), true)];
        if (attempt > 1) buttons.push(button('Go on anyway', () => choose(true)));
        show(line('h1', 'Fix the sound first'), row(...buttons));
        clearInterval(this.watch);
      });
      this.leave = null;
      warn('');
      this.watch = window.setInterval(() => this.check(), 500);
      if (goOn) return true;
    }
    return false;
  }

  private async read(): Promise<void> {
    const { outbox } = this.capture;
    let at = 0;
    while (at < this.cards.length && !this.stopped) {
      const card = this.cards[at];
      const number = this.state.cards.findIndex((other) => other.card === card.card) + 1;
      progress.textContent = `Card ${number} of ${this.state.cards.length}, block ${card.block} of 4`;
      show(line('h1', `Next: ${card.title}`), line('p', card.instruction));
      await wait(PREVIEW_MS);
      if (this.stopped) return;
      outbox.event('reading_start', { card: card.card, sample: outbox.samples });
      const from = this.capture.levels.length;
      const step = await this.ask(
        [line('h1', card.title), line('p', card.instruction), line('p', card.passage, 'passage')],
        HOLD_MS,
        at > 0
      );
      const silent = this.capture.levels.slice(from).every((level) => level.db < SILENT_DB);
      if (step === 'done' && silent) {
        outbox.event('reading_void', { card: card.card, reason: 'silent' });
        warn('The microphone heard nothing. Check it, then read this card again.');
        continue;
      }
      if (step === 'done') {
        outbox.event('reading_end', { card: card.card, sample: outbox.samples });
        at += 1;
        continue;
      }
      const reason = this.stopped ? 'capture_lost' : step === 'back' ? 'went_back' : 'read_again';
      outbox.event('reading_void', { card: card.card, reason });
      if (step === 'back') {
        at -= 1;
        outbox.event('reading_void', { card: this.cards[at].card, reason: 'redo' });
      }
    }
  }

  /** Shows a text until the speaker leaves it. Done opens late, so a double press cannot skip. */
  private async ask(nodes: HTMLElement[], holdMs: number, back?: boolean): Promise<Step> {
    const step = await new Promise<Step>((leave) => {
      this.leave = leave;
      const done = button('Done', () => leave('done'), true);
      done.disabled = true;
      setTimeout(() => {
        done.disabled = false;
        if (done.isConnected) done.focus();
      }, holdMs);
      const others: HTMLElement[] = [];
      if (back !== undefined) {
        const redo = button('Redo the last one', () => leave('back'));
        redo.disabled = !back;
        others.push(
          button('Read this one again', () => leave('again')),
          redo
        );
      }
      show(...nodes, row(done, ...others));
    });
    this.leave = null;
    return step;
  }
}

async function runBlock(core: VocalCore): Promise<void> {
  let state = await loadState();
  const first = state.cards.find((card) => card.card === state.next);
  if (!first) return finished();
  // Both readings of a pair belong to one capture, so a pair cut in half starts over.
  const halves = state.cards.filter((card) => card.pair === first.pair);
  for (const card of halves)
    if (state.kept.includes(card.card)) {
      await post(
        '/api/event',
        JSON.stringify({ type: 'reading_void', card: card.card, reason: 'new_capture' })
      );
      state = await loadState();
    }
  const cards = state.cards.filter(
    (card) => card.block === first.block && !state.kept.includes(card.card)
  );
  let reason = '';
  let block: Block | null = null;
  const lost = (why: string) => {
    reason ||= why;
    block?.halt();
  };
  const capture = await openCapture(core, state, first.block, lost);
  block = new Block(capture, state, cards, lost);
  if (reason) block.halt();
  await block.run();
  show(line('h1', 'Saving'), line('p', 'Keep this page open.'));
  const late = window.setInterval(() => {
    if (capture.outbox.lateS > LATE_S)
      warn('Sound is not being saved. Keep this page open and check that the program still runs.');
  }, 1000);
  await capture.stop();
  clearInterval(late);
  await rest(core, reason ? null : cards);
  warn(reason && `${reason} Every finished pair is saved.`);
}

function finished(): void {
  progress.textContent = '';
  show(
    line('h1', 'All forty are saved'),
    line('p', 'You can close this page. Come back on a later day for the listening step.')
  );
}

function offline(core: VocalCore): void {
  warn('The page cannot reach the program. Start it again, then press Try again.');
  const retry = () =>
    rest(core, null).then(
      () => warn(''),
      () => offline(core)
    );
  show(line('h1', 'The program is not running'), row(button('Try again', retry, true)));
}

/** The screen between blocks. The last pair can still be repeated from here. */
async function rest(core: VocalCore, just: Card[] | null): Promise<void> {
  const state = await loadState();
  const start = (text: string) =>
    button(
      text,
      () => {
        show(line('h1', 'Starting the microphone'));
        runBlock(core).catch((error: unknown) => {
          const refused = error instanceof DOMException && error.name === 'NotAllowedError';
          // A failed request is a TypeError: the program is gone, and the microphone is fine.
          if (error instanceof TypeError) return void offline(core);
          warn(
            refused
              ? 'The browser may not use the microphone. Allow it, then try again.'
              : 'The microphone could not start. Check it, then try again.'
          );
          rest(core, null).catch(() => offline(core));
        });
      },
      true
    );
  const last = just?.at(-1);
  const again =
    last &&
    button('Redo the last two', async () => {
      try {
        for (const card of state.cards.filter((other) => other.pair === last.pair))
          await post(
            '/api/event',
            JSON.stringify({ type: 'reading_void', card: card.card, reason: 'redo' })
          );
        await rest(core, null);
      } catch {
        offline(core);
      }
    });
  if (!state.next) {
    finished();
    if (again) stage.append(row(again));
    return;
  }
  progress.textContent = `${state.kept.length} of ${state.cards.length} cards saved`;
  if (just)
    show(
      line('h1', 'Saved. Take a rest'),
      line('p', 'Drink some water. Go on when your voice feels easy, or stop for today.'),
      row(start('Start the next part'), ...(again ? [again] : []))
    );
  else
    show(
      line('h1', state.kept.length ? 'Ready to go on' : 'Reading session'),
      line(
        'p',
        'Read each card aloud as it says. Both cards of a pair have the same text. If you cough, slip or read the wrong card, use the buttons under the text. Stop if anything hurts.'
      ),
      row(start(`Start block ${state.block}`))
    );
}

async function main(): Promise<void> {
  show(line('p', 'Loading'));
  const module = await WebAssembly.compileStreaming(fetch('/core.wasm'));
  const core = await loadVocalCore(module);
  // Two open copies would write into each other's readings.
  await navigator.locks.request('microphone-session', { ifAvailable: true }, async (lock) => {
    if (!lock) {
      show(line('h1', 'Already open'), line('p', 'Use the other tab, or close it and reload.'));
      return;
    }
    navigator.wakeLock?.request('screen').catch(() => {});
    await rest(core, null);
    await new Promise(() => {});
  });
}

main().catch(() => {
  warn('The page could not reach the program. Check that it still runs, then reload.');
  show();
});
