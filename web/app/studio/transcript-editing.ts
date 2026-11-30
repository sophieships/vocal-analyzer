import type { AnalysisReport, Contracts } from '../application/contracts';
import type { TranscriptSource, TypedWord } from '../application/operations';
import { button, setButtonKind } from '../components/button';
import { icon } from '../components/icons';
import { clockSpan } from '../recordings-format';
import { editable, editingMachine, openRow, settle, type Editing } from './editing-machine';
import * as E from './transcript-edit-logic';
import { heardPopover, type Heard } from './transcript-heard';
import { rowEditor } from './transcript-row-editor';
import * as T from './transcript-rows-logic';

/*
 * Correcting the reading's words in place (TRANSCRIPT-EDITING.md), drawn from editing-machine.ts.
 * With a mouse or a pen a click on a row's words plays from the word and puts the caret at the
 * clicked letter; on a touch screen "Edit" in the Transcript header makes a tap place the caret
 * until "Done". The rows stay as drawn until nothing is open and every save has landed, then draw
 * again from the stored words, so a save never moves a row from under the caret. A changed word
 * is underlined and shows "Whisper heard"; "Show Whisper's words" swaps every row; "Re-analyze
 * with your words" shows while the saved words differ from the ones the analysis used.
 */

type EditedTranscript = Contracts['EditedTranscript'];
type Report = Pick<AnalysisReport, 'transcript' | 'timeline' | 'targets'>;

/** What editing asks of the reading (transcript-edits.ts). */
export interface EditHooks {
  /** Before the first row opens: resolves true once the words may be edited, false to leave them. */
  begin(): Promise<boolean>;
  /** Stores the whole transcript; the stored edit, or null when storing failed and was reported. */
  commit(words: TypedWord[]): Promise<EditedTranscript | null>;
  /** "Re-analyze with your words". */
  reanalyze(): void;
}

export interface RowView {
  row: T.TranscriptRow;
  node: HTMLElement;
  words: HTMLElement[];
}

/** What editing asks of the rows (transcript-rows.ts). */
interface Rows {
  views(): readonly RowView[];
  result(): Report | null;
  /** Draws every row again. */
  render(): void;
  /** Draws row `index` again in place. */
  redraw(index: number): void;
  seek(time: number): void;
}

const range = (row: T.TranscriptRow) => clockSpan(row.start, row.end);
const middle = (row: T.TranscriptRow) => (row.start + row.end) / 2;
const coarse = () => typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches;

// The caret's offset in `words`' text at a point on screen, null when the point is not in them.
function caretAt(words: HTMLElement, x: number, y: number): number | null {
  const doc = words.ownerDocument as Document & {
    caretPositionFromPoint?(x: number, y: number): { offsetNode: Node; offset: number } | null;
  };
  const position = doc.caretPositionFromPoint?.(x, y);
  const range = position ? null : doc.caretRangeFromPoint?.(x, y);
  const node = position?.offsetNode ?? range?.startContainer;
  if (!node || !words.contains(node)) return null;
  const before = doc.createRange();
  before.setStart(words, 0);
  before.setEnd(node, position?.offset ?? range!.startOffset);
  return before.toString().length;
}

// Before a recording opens, and after it closes.
const CLOSED: Editing = {
  kind: 'closed',
  flush: false,
  edited: null,
  drawn: null,
  typed: new Map(),
  whisper: false,
  touch: false,
  agreed: false,
};

export class TranscriptEditing {
  _rows: Rows;
  _hooks: EditHooks | null = null;
  _machine: ReturnType<typeof editingMachine> | null = null;
  // The open row's text box.
  _input: HTMLTextAreaElement | null = null;
  _reach: { start: number; end: number }[] = [];
  _pointer = 'mouse';
  _heard: ReturnType<typeof heardPopover>;
  _swap: HTMLButtonElement;
  _rerun: HTMLButtonElement;
  _toggle: HTMLButtonElement;
  _onRerun: ((shown: boolean) => void) | null = null;

  constructor(host: HTMLElement, rows: Rows) {
    this._rows = rows;
    this._heard = heardPopover(host, (word) => this._heardOf(word));
    this._swap = button({
      label: "Show Whisper's words",
      kind: 'quiet',
      dense: true,
      onPress: () => this._swapWords(),
    });
    this._rerun = button({
      label: 'Re-analyze with your words',
      kind: 'secondary',
      dense: true,
      onPress: () => this._hooks?.reanalyze(),
    });
    this._rerun.prepend(icon('rotate-ccw', 18));
    this._toggle = button({
      label: 'Edit',
      kind: 'secondary',
      dense: true,
      onPress: () => void this._toggleEditing(),
    });
    host.addEventListener(
      'pointerdown',
      (event) => {
        this._pointer = event.pointerType || 'mouse';
      },
      true
    );
    // A mouse press on editable words keeps the focus where it is, so the click places the caret.
    host.addEventListener('mousedown', (event) => {
      if (event.button === 0 && (event.target as Element).closest('.va-trow__words[tabindex]'))
        event.preventDefault();
    });
    // Enter on focused words opens them with the caret at the end.
    host.addEventListener('keydown', (event) => {
      const words = event.target as HTMLElement;
      if (event.key !== 'Enter' || !words.matches('.va-trow__words[tabindex]')) return;
      event.preventDefault();
      const index = this._indexOf(words);
      if (index >= 0) void this._openAt(index, Infinity);
    });
  }

  get _state(): Editing {
    return this._machine?.get() ?? CLOSED;
  }

  /**
   * Opens the recording's words for editing from its stored edit, before its report draws. When
   * `signal` aborts, a row left open or words a failed save left are saved once and editing ends.
   */
  start(edited: EditedTranscript | null, hooks: EditHooks, signal: AbortSignal) {
    // Saves run one after another; each sends the whole transcript as the rows stand when it starts.
    let queue: Promise<unknown> = Promise.resolve();
    const machine = editingMachine(edited, (state) => {
      const body = E.transcriptBody(
        this._rows.views().map((view) => view.row),
        state.typed
      );
      const stored = queue.then(() => hooks.commit(body));
      queue = stored;
      return stored;
    });
    this._machine = machine;
    this._hooks = hooks;
    this._input = null;
    let shown = machine.get();
    const unsubscribe = machine.subscribe((state) => {
      const was = shown;
      shown = state;
      this._changed(was, state);
    });
    signal.addEventListener(
      'abort',
      () => {
        unsubscribe();
        const current = this._machine === machine;
        machine.dispatch({ type: 'close', text: current ? this._openText(machine.get()) : null });
        if (current) {
          this._machine = null;
          this._hooks = null;
          this._input = null;
        }
      },
      { once: true }
    );
  }

  /** The words the rows are drawn from. */
  words(result: Report): T.TimedWord[] {
    const { drawn } = this._state;
    return drawn ? E.editedWords(drawn) : T.reportWords(result);
  }

  /** Called as the rows draw: the popover goes, and each row's reach for Whisper's words is kept. */
  drawing(rows: T.TranscriptRow[]) {
    this._heard.hide();
    this._reach = E.rowReaches(rows);
  }

  // Whisper's words in the row's reach as one line, when the row's words differ from them.
  _whisperLine(row: T.TranscriptRow, index: number): string | null {
    const reach = this._reach[index];
    const { drawn } = this._state;
    if (!drawn || !reach) return null;
    const line = E.typedWords(E.lineOf(E.originalWords(drawn.whisper_words, reach))).join(' ');
    return T.rowEdited(row) || line !== E.lineOf(row.words) ? line : null;
  }

  /** The words row `index` shows, and whether playback marks them one by one. */
  shown(row: T.TranscriptRow, index: number): { words: T.RowWord[]; marked: boolean } {
    const state = this._state;
    const typed = state.typed.get(index);
    if (typed !== undefined) {
      return {
        words: E.typedWords(typed).map((text) => ({
          text,
          start: row.start,
          end: row.end,
          outside: null,
          changed: false,
          unsure: false,
          joins_previous: false,
        })),
        marked: false,
      };
    }
    const result = this._rows.result();
    if (state.whisper && result && state.drawn && this._whisperLine(row, index) !== null) {
      return {
        words: T.rowWords(result, E.originalWords(state.drawn.whisper_words, this._reach[index])),
        marked: false,
      };
    }
    return { words: row.words, marked: true };
  }

  // A click or tap places the caret: with a mouse or a pen, or on a touch screen while editing.
  _places() {
    const state = this._state;
    return (
      editable(state) &&
      !state.whisper &&
      (coarse() ? state.touch : this._pointer !== 'touch' || state.touch)
    );
  }

  /** Makes a row's words take the caret, and its changed words the popover, as editing allows. */
  decorate(words: HTMLElement) {
    const state = this._state;
    // The words are read as they are; Enter opens them.
    if (editable(state) && !state.whisper && (!coarse() || state.touch)) {
      words.tabIndex = 0;
      words.setAttribute('aria-keyshortcuts', 'Enter');
    }
    if (!state.touch)
      for (const word of words.querySelectorAll<HTMLElement>('.va-trow__word.is-changed'))
        word.tabIndex = 0;
  }

  /** The Transcript header's controls, as editing stands. */
  controls(): HTMLElement[] {
    const state = this._state;
    // While touch editing the person types their own words, so Whisper's stay out of the way.
    this._swap.hidden = !E.hasEdit(state.drawn) || state.touch;
    this._swap.lastChild!.textContent = state.whisper ? 'Show your words' : "Show Whisper's words";
    this._offerRerun(editable(state) && E.analysisStale(state.edited));
    this._toggle.hidden = !editable(state) || !coarse();
    this._toggle.lastChild!.textContent = state.touch ? 'Done' : 'Edit';
    setButtonKind(this._toggle, state.touch ? 'primary' : 'secondary');
    return [this._swap, this._rerun, this._toggle];
  }

  /** Hears whether the Transcript header shows "Re-analyze with your words", each time the header draws or goes. */
  onRerun(fn: (shown: boolean) => void) {
    this._onRerun = fn;
  }

  /** The Transcript header went, and "Re-analyze with your words" with it. */
  cleared() {
    this._offerRerun(false);
  }

  _offerRerun(shown: boolean) {
    this._rerun.hidden = !shown;
    this._onRerun?.(shown);
  }

  /** The Transcript header's caption: the rows' count, how many the person edited, and how to edit. */
  caption(rows: T.TranscriptRow[]): string {
    const state = this._state;
    const caption = T.transcriptCaption(
      rows,
      rows.filter((row, i) => this._whisperLine(row, i) !== null).length
    );
    if (state.whisper) return caption + " Showing Whisper's words.";
    if (!editable(state)) return caption;
    if (state.touch) return caption + ' Tap the words to correct them.';
    return coarse() ? caption : caption + ' Click a word to play from it or correct it.';
  }

  /** Whether touch editing is on: the transcript keeps its header on screen and the timeline does not dock. */
  get touchEditing() {
    return this._state.touch;
  }

  /** A click in the rows: true when editing took it; a changed word tapped outside editing shows "Whisper heard". */
  click(event: MouseEvent): boolean {
    const target = event.target as Element;
    if (target.closest('.va-trow__input, .va-heard')) return true;
    const words = target.closest<HTMLElement>('.va-trow__words');
    const index = words ? this._indexOf(words) : -1;
    if (index < 0) return false;
    const word = target.closest<HTMLElement>('.va-trow__word');
    if (!this._places()) {
      if (word?.classList.contains('is-changed') && this._pointer === 'touch')
        this._heard.show(word);
      return false;
    }
    let caret = caretAt(words!, event.clientX, event.clientY);
    if (caret === null && word) {
      const before = document.createRange();
      before.setStart(words!, 0);
      before.setEnd(word, word.childNodes.length);
      caret = before.toString().length;
    }
    if (word && !this._state.touch) this._rows.seek(parseFloat(word.dataset.start ?? ''));
    void this._openAt(index, caret ?? Infinity);
    return true;
  }

  _indexOf(words: HTMLElement) {
    return this._rows.views().findIndex((view) => view.node.contains(words));
  }

  // Draws what a transition changed: every row when the words they draw from or the way they read
  // changed, else the row that closed and the rows whose typed words changed.
  _changed(was: Editing, now: Editing) {
    const open = openRow(now);
    const closed = openRow(was) !== null && openRow(was) !== open ? openRow(was) : null;
    if (closed !== null) this._input = null;
    if (
      was.drawn !== now.drawn ||
      was.whisper !== now.whisper ||
      was.touch !== now.touch ||
      (open === null &&
        (editable(was) !== editable(now) || (was.typed.size > 0 && now.typed.size === 0)))
    ) {
      this._rows.render();
      return;
    }
    const redraw = new Set(closed === null ? [] : [closed]);
    for (const index of new Set([...was.typed.keys(), ...now.typed.keys()])) {
      if (index !== open && was.typed.get(index) !== now.typed.get(index)) redraw.add(index);
    }
    for (const index of redraw) this._rows.redraw(index);
  }

  // The open row's words as the person left them: null when they read as the row's own words.
  _openText(state: Editing): string | null {
    const index = openRow(state);
    const view = index === null ? undefined : this._rows.views()[index];
    if (!this._input || !view) return null;
    return E.typedWords(this._input.value).join(' ') === E.lineOf(view.row.words)
      ? null
      : this._input.value;
  }

  // Opens the row at `index` with the caret `caret` characters in. The row is found again by its
  // time after the open row closes, in case the rows drew again.
  async _openAt(index: number, caret: number) {
    const machine = this._machine;
    const hooks = this._hooks;
    const target = this._rows.views()[index];
    if (
      !machine ||
      !hooks ||
      !target ||
      !editable(machine.get()) ||
      openRow(machine.get()) === index
    )
      return;
    if (!machine.get().agreed && (!(await hooks.begin()) || this._machine !== machine)) return;
    this._leaveOpen();
    const at = middle(target.row);
    index = this._rows.views().findIndex((view) => view.row.start <= at && at <= view.row.end);
    const view = this._rows.views()[index];
    if (!view) return;
    machine.dispatch({ type: 'open-row', index });
    if (openRow(machine.get()) !== index) return;
    this._heard.hide();
    const editor = rowEditor({
      text: machine.get().typed.get(index) ?? E.lineOf(view.row.words),
      label: 'Words, ' + range(view.row),
      next: () => this._next(index),
      leave: () => this._leave(index),
      blur: () => {
        if (this._input === editor.input) this._leaveOpen();
      },
    });
    view.node.classList.add('is-editing');
    view.node.querySelector('.va-trow__words')?.replaceWith(editor.input);
    this._input = editor.input;
    editor.place(caret);
    editor.input.scrollIntoView?.({ block: 'nearest' }); // jsdom has none
  }

  // Leaves the open row, which saves the transcript when its words changed.
  _leaveOpen() {
    const machine = this._machine;
    const index = machine ? openRow(machine.get()) : null;
    if (machine && index !== null)
      machine.dispatch({ type: 'leave-row', index, text: this._openText(machine.get()) });
  }

  _next(index: number) {
    if (index + 1 >= this._rows.views().length) {
      this._leave(index);
      return;
    }
    void this._openAt(index + 1, 0);
  }

  // Escape: the row is saved and focus goes to its time, where Space plays or pauses.
  _leave(index: number) {
    this._leaveOpen();
    this._rows
      .views()
      [index]?.node.querySelector<HTMLElement>('.va-trow__time')
      ?.focus({ preventScroll: true });
  }

  _heardOf(word: HTMLElement): Heard | null {
    const views = this._rows.views();
    const index = views.findIndex((view) => view.node.contains(word));
    const line = index >= 0 ? this._whisperLine(views[index].row, index) : null;
    if (line === null) return null;
    return { line, restore: editable(this._state) ? () => this._restore(index, line) : null };
  }

  // "Whisper heard"'s restore: the row reads Whisper's words, saved as if the person typed them.
  _restore(index: number, line: string) {
    this._leaveOpen();
    this._machine?.dispatch({ type: 'leave-row', index, text: line });
    this._rows
      .views()
      [index]?.node.querySelector<HTMLElement>('.va-trow__time')
      ?.focus({ preventScroll: true });
  }

  _swapWords() {
    this._leaveOpen();
    this._machine?.dispatch({ type: 'swap-words' });
  }

  async _toggleEditing() {
    const machine = this._machine;
    const hooks = this._hooks;
    if (!machine || !hooks) return;
    if (machine.get().touch) this._leaveOpen();
    else if (!machine.get().agreed && (!(await hooks.begin()) || this._machine !== machine)) return;
    machine.dispatch({ type: 'toggle-touch' });
  }

  /**
   * Settles the words for a re-analysis: an open row, or words a failed save left, are saved
   * first and the words turn read only. The words the re-analysis uses once every save landed;
   * null when a save failed, with the open row still open.
   */
  settle(): Promise<TranscriptSource | null> {
    return this._machine
      ? settle(this._machine, this._openText(this._machine.get()))
      : Promise.resolve(null);
  }

  /** The re-analysis with these words started. */
  started() {
    this._machine?.dispatch({ type: 'rerun-started' });
  }

  /** The re-analysis ended: when it did not run, the words are editable again. */
  ended(ran: boolean) {
    this._machine?.dispatch({ type: 'rerun-ended', ran });
  }
}
