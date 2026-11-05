import type { AnalysisReport, Contracts } from '../application/contracts';
import type { TypedWord } from '../application/operations';
import { button, setButtonKind } from '../components/button';
import { icon } from '../components/icons';
import { clockSpan } from '../recordings-format';
import * as E from './transcript-edit-logic';
import { heardPopover, type Heard } from './transcript-heard';
import { rowEditor } from './transcript-row-editor';
import * as T from './transcript-rows-logic';

/*
 * Correcting the reading's words in place (TRANSCRIPT-EDITING.md). With a mouse or a pen a click
 * on a row's words plays from the word and puts the caret at the clicked letter; on a touch screen
 * "Edit" in the Transcript header makes a tap place the caret until "Done". One row is open at a
 * time; leaving it saves the whole transcript. The rows stay as drawn until nothing is open and
 * every save has landed, then draw again from the stored words, so a save never moves a row from
 * under the caret. A changed word is underlined and shows "Whisper heard"; "Show Whisper's words"
 * swaps every row; "Re-analyze with your words" shows while the saved words differ from the ones
 * the analysis used.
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

export interface RowView { row: T.TranscriptRow; node: HTMLElement; words: HTMLElement[] }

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
  const doc = words.ownerDocument as Document & { caretPositionFromPoint?(x: number, y: number): { offsetNode: Node; offset: number } | null };
  const position = doc.caretPositionFromPoint?.(x, y);
  const range = position ? null : doc.caretRangeFromPoint?.(x, y);
  const node = position?.offsetNode ?? range?.startContainer;
  if (!node || !words.contains(node)) return null;
  const before = doc.createRange();
  before.setStart(words, 0);
  before.setEnd(node, position?.offset ?? range!.startOffset);
  return before.toString().length;
}

export class TranscriptEditing {
  _rows: Rows;
  // The latest stored edit, and the one the rows are drawn from.
  _edited: EditedTranscript | null = null;
  _drawn: EditedTranscript | null = null;
  _hooks: EditHooks | null = null;
  _agreed = false;
  _reach: { start: number; end: number }[] = [];
  _whisper = false;
  _touchEditing = false;
  _open: { index: number; input: HTMLTextAreaElement } | null = null;
  // Rows corrected since the rows were drawn, by index; they read as typed until they draw again.
  _typed = new Map<number, string>();
  _saving = 0;
  _queue: Promise<unknown> = Promise.resolve();
  _failed = false;
  _pointer = 'mouse';
  _heard: ReturnType<typeof heardPopover>;
  _swap: HTMLButtonElement;
  _rerun: HTMLButtonElement;
  _toggle: HTMLButtonElement;
  _onRerun: ((shown: boolean) => void) | null = null;

  constructor(host: HTMLElement, rows: Rows) {
    this._rows = rows;
    this._heard = heardPopover(host, word => this._heardOf(word));
    this._swap = button({ label: 'Show Whisper\'s words', kind: 'quiet', dense: true, onPress: () => this._swapWords() });
    this._rerun = button({ label: 'Re-analyze with your words', kind: 'secondary', dense: true, onPress: () => this._hooks?.reanalyze() });
    this._rerun.prepend(icon('rotate-ccw', 18));
    this._toggle = button({ label: 'Edit', kind: 'secondary', dense: true, onPress: () => void this._toggleEditing() });
    host.addEventListener('pointerdown', event => { this._pointer = event.pointerType || 'mouse'; }, true);
    // A mouse press on editable words keeps the focus where it is, so the click places the caret.
    host.addEventListener('mousedown', event => {
      if (event.button === 0 && (event.target as Element).closest('.va-trow__words[tabindex]')) event.preventDefault();
    });
    // Enter on focused words opens them with the caret at the end.
    host.addEventListener('keydown', event => {
      const words = event.target as HTMLElement;
      if (event.key !== 'Enter' || !words.matches('.va-trow__words[tabindex]')) return;
      event.preventDefault();
      const index = this._indexOf(words);
      if (index >= 0) void this._openAt(index, Infinity);
    });
  }

  /** The stored edit the rows read and the hooks that make them editable (null: read only), for the next recording. */
  set(edited: EditedTranscript | null, hooks: EditHooks | null) {
    this._edited = this._drawn = edited;
    this._hooks = hooks;
    this._agreed = false;
  }

  /** Before a new report draws: nothing open, nothing typed, the person's words shown. */
  reset() {
    this._open = null;
    this._typed.clear();
    this._failed = false;
    this._whisper = false;
    this._touchEditing = false;
    this._heard.hide();
  }

  /** The words the rows are drawn from. */
  words(result: Report): T.TimedWord[] {
    return this._drawn ? E.editedWords(this._drawn) : T.reportWords(result);
  }

  /** The latest stored edit. */
  get edited() { return this._edited; }

  /** Called as the rows draw: the popover goes, and each row's reach for Whisper's words is kept. */
  drawing(rows: T.TranscriptRow[]) {
    this._heard.hide();
    this._reach = E.rowReaches(rows);
  }

  // Whisper's words in the row's reach as one line, when the row's words differ from them.
  _whisperLine(row: T.TranscriptRow, index: number): string | null {
    const reach = this._reach[index];
    if (!this._drawn || !reach) return null;
    const line = E.typedWords(E.lineOf(E.originalWords(this._drawn.whisper_words, reach))).join(' ');
    return T.rowEdited(row) || line !== E.lineOf(row.words) ? line : null;
  }

  /** The words row `index` shows, and whether playback marks them one by one. */
  shown(row: T.TranscriptRow, index: number): { words: T.RowWord[]; marked: boolean } {
    const typed = this._typed.get(index);
    if (typed !== undefined) {
      return { words: E.typedWords(typed).map(text => ({ text, start: row.start, end: row.end, outside: null, changed: false, unsure: false, joins_previous: false })), marked: false };
    }
    const result = this._rows.result();
    if (this._whisper && result && this._drawn && this._whisperLine(row, index) !== null) {
      return { words: T.rowWords(result, E.originalWords(this._drawn.whisper_words, this._reach[index])), marked: false };
    }
    return { words: row.words, marked: true };
  }

  // A click or tap places the caret: with a mouse or a pen, or on a touch screen while editing.
  _places() {
    return this._hooks !== null && !this._whisper && (coarse() ? this._touchEditing : this._pointer !== 'touch' || this._touchEditing);
  }

  /** Makes a row's words take the caret, and its changed words the popover, as editing allows. */
  decorate(words: HTMLElement) {
    // The words are read as they are; Enter opens them.
    if (this._hooks && !this._whisper && (!coarse() || this._touchEditing)) {
      words.tabIndex = 0;
      words.setAttribute('aria-keyshortcuts', 'Enter');
    }
    if (!this._touchEditing) for (const word of words.querySelectorAll<HTMLElement>('.va-trow__word.is-changed')) word.tabIndex = 0;
  }

  /** The Transcript header's controls, as editing stands. */
  controls(): HTMLElement[] {
    // While touch editing the person types their own words, so Whisper's stay out of the way.
    this._swap.hidden = !E.hasEdit(this._drawn) || this._touchEditing;
    this._swap.lastChild!.textContent = this._whisper ? 'Show your words' : 'Show Whisper\'s words';
    this._offerRerun(!!this._hooks && E.analysisStale(this._edited));
    this._toggle.hidden = !this._hooks || !coarse();
    this._toggle.lastChild!.textContent = this._touchEditing ? 'Done' : 'Edit';
    setButtonKind(this._toggle, this._touchEditing ? 'primary' : 'secondary');
    return [this._swap, this._rerun, this._toggle];
  }

  /** Hears whether the Transcript header shows "Re-analyze with your words", each time the header draws or goes. */
  onRerun(fn: (shown: boolean) => void) { this._onRerun = fn; }

  /** The Transcript header went, and "Re-analyze with your words" with it. */
  cleared() { this._offerRerun(false); }

  _offerRerun(shown: boolean) {
    this._rerun.hidden = !shown;
    this._onRerun?.(shown);
  }

  /** The Transcript header's caption: the rows' count, how many the person edited, and how to edit. */
  caption(rows: T.TranscriptRow[]): string {
    const caption = T.transcriptCaption(rows, rows.filter((row, i) => this._whisperLine(row, i) !== null).length);
    if (this._whisper) return caption + ' Showing Whisper\'s words.';
    if (!this._hooks) return caption;
    if (this._touchEditing) return caption + ' Tap the words to correct them.';
    return coarse() ? caption : caption + ' Click a word to play from it or correct it.';
  }

  /** Whether touch editing is on: the transcript keeps its header on screen and the timeline does not dock. */
  get touchEditing() { return this._touchEditing; }

  /** A click in the rows: true when editing took it; a changed word tapped outside editing shows "Whisper heard". */
  click(event: MouseEvent): boolean {
    const target = event.target as Element;
    if (target.closest('.va-trow__input, .va-heard')) return true;
    const words = target.closest<HTMLElement>('.va-trow__words');
    const index = words ? this._indexOf(words) : -1;
    if (index < 0) return false;
    const word = target.closest<HTMLElement>('.va-trow__word');
    if (!this._places()) {
      if (word?.classList.contains('is-changed') && this._pointer === 'touch') this._heard.show(word);
      return false;
    }
    let caret = caretAt(words!, event.clientX, event.clientY);
    if (caret === null && word) {
      const before = document.createRange();
      before.setStart(words!, 0);
      before.setEnd(word, word.childNodes.length);
      caret = before.toString().length;
    }
    if (word && !this._touchEditing) this._rows.seek(parseFloat(word.dataset.start ?? ''));
    void this._openAt(index, caret ?? Infinity);
    return true;
  }

  _indexOf(words: HTMLElement) {
    return this._rows.views().findIndex(view => view.node.contains(words));
  }

  // Opens the row at `index` with the caret `caret` characters in. The row is found again by its
  // time after the open row closes, in case the rows drew again.
  async _openAt(index: number, caret: number) {
    const hooks = this._hooks;
    const target = this._rows.views()[index];
    if (!hooks || !target || this._open?.index === index) return;
    if (!this._agreed) {
      if (!await hooks.begin() || this._hooks !== hooks) return;
      this._agreed = true;
    }
    this._close();
    const at = middle(target.row);
    index = this._rows.views().findIndex(view => view.row.start <= at && at <= view.row.end);
    const view = this._rows.views()[index];
    if (!view) return;
    this._heard.hide();
    const editor = rowEditor({
      text: this._typed.get(index) ?? E.lineOf(view.row.words),
      label: 'Words, ' + range(view.row),
      next: () => this._next(index),
      leave: () => this._leave(index),
      blur: () => { if (this._open?.input === editor.input) this._close(); },
    });
    view.node.classList.add('is-editing');
    view.node.querySelector('.va-trow__words')?.replaceWith(editor.input);
    this._open = { index, input: editor.input };
    editor.place(caret);
    editor.input.scrollIntoView?.({ block: 'nearest' }); // jsdom has none
  }

  // Closes the open row and saves the transcript when its words changed.
  _close() {
    const open = this._open;
    if (!open) return;
    this._open = null;
    const view = this._rows.views()[open.index];
    const before = this._typed.get(open.index);
    if (E.typedWords(open.input.value).join(' ') === E.lineOf(view.row.words)) this._typed.delete(open.index);
    else this._typed.set(open.index, open.input.value);
    this._rows.redraw(open.index);
    if (this._typed.get(open.index) !== before) this._save();
    else this._settled();
  }

  _next(index: number) {
    if (index + 1 >= this._rows.views().length) { this._leave(index); return; }
    void this._openAt(index + 1, 0);
  }

  // Escape: the row is saved and focus goes to its time, where Space plays or pauses.
  _leave(index: number) {
    this._close();
    this._rows.views()[index]?.node.querySelector<HTMLElement>('.va-trow__time')?.focus({ preventScroll: true });
  }

  _save() {
    const hooks = this._hooks;
    if (!hooks) return;
    const body = E.transcriptBody(this._rows.views().map(view => view.row), this._typed);
    this._saving += 1;
    this._queue = this._queue.then(() => hooks.commit(body)).then(stored => {
      this._saving -= 1;
      if (this._hooks !== hooks) return;
      this._failed = stored === null;
      if (stored) this._edited = stored;
      this._settled();
    });
  }

  // Once nothing is open or in flight and the last save landed, the rows draw from the stored words.
  _settled() {
    if (this._open || this._saving || this._failed) return;
    const changed = this._typed.size > 0 || this._drawn !== this._edited;
    this._typed.clear();
    this._drawn = this._edited;
    if (changed) this._rows.render();
  }

  _heardOf(word: HTMLElement): Heard | null {
    const views = this._rows.views();
    const index = views.findIndex(view => view.node.contains(word));
    const line = index >= 0 ? this._whisperLine(views[index].row, index) : null;
    if (line === null) return null;
    return { line, restore: this._hooks ? () => this._restore(index, line) : null };
  }

  _restore(index: number, line: string) {
    this._close();
    this._typed.set(index, line);
    this._rows.redraw(index);
    this._save();
    this._rows.views()[index]?.node.querySelector<HTMLElement>('.va-trow__time')?.focus({ preventScroll: true });
  }

  _swapWords() {
    this._close();
    this._whisper = !this._whisper;
    this._rows.render();
  }

  async _toggleEditing() {
    const hooks = this._hooks;
    if (!hooks) return;
    if (this._touchEditing) {
      this._close();
      this._touchEditing = false;
    } else {
      if (!this._agreed && (!await hooks.begin() || this._hooks !== hooks)) return;
      this._agreed = true;
      this._whisper = false;
      this._touchEditing = true;
    }
    this._rows.render();
  }

  /**
   * Ends editing for a re-analysis: the open row is saved, every save lands and the words turn
   * read only. True once the stored words are the person's; false when a save failed.
   */
  async settle(): Promise<boolean> {
    this._close();
    await this._queue;
    if (this._failed) return false;
    this._hooks = null;
    this._touchEditing = false;
    this._rows.render();
    return true;
  }

  /** Leaving the reading: the open row, or a transcript whose save failed, is saved. */
  leave() {
    this._close();
    if (this._failed && this._typed.size) this._save();
  }
}
