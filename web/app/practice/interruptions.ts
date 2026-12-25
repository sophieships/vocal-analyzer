/*
 * What Practice shows when a take ends without Stop (SYSTEM-STATES.md §4; PRACTICE.md "One primary
 * action, by screen"). A take that ended early keeps the audio recorded so far: a notice says what
 * happened, the gauge stays dimmed behind it, and Review the take opens the recap. On phones the
 * choice sits in the recap and interruption action bar in the tab bar's place. A take that heard
 * no voice is discarded and ends in a notice in place of the recap, with Try again on the circle.
 */
import { actionBar } from '../components/action-bar';
import { notice } from '../components/notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from '../components/sheet';
import { recordingDownloadButton } from '../shared/dom-helpers';
import type { PracticeSurface } from './surface';
import type { TakeInterruption } from './take-machine';
import { setStartLabel, showRecap } from './transport';

// Closes the notice on screen, if any; a new take or a decision closes it.
let closeOpen: (() => void) | null = null;

export function closeInterruption() {
  closeOpen?.();
}

function place(
  surface: PracticeSurface,
  node: HTMLElement,
  bar: HTMLElement | null,
  state: string
) {
  const { ui } = surface;
  closeInterruption();
  node.setAttribute('tabindex', '-1');
  ui.noticeSlot.prepend(node);
  placeSheetNotice(node);
  if (bar) ui.transport.root.after(bar);
  ui.main.dataset.interrupted = state;
  closeOpen = () => {
    closeOpen = null;
    focusBeforeNoticeRemoval(node);
    node.remove();
    bar?.remove();
    delete ui.main.dataset.interrupted;
    setStartLabel(surface, 'Start');
  };
  node.focus();
}

/** The take ended early and its audio was kept: Review the take (primary) or Discard. */
export function showInterruption(surface: PracticeSurface, interruption: TakeInterruption) {
  const { ui, decision } = surface;
  const review = () => {
    closeInterruption();
    showRecap(surface);
    ui.recapPanel.focus();
  };
  const discard = async () => {
    // Keep it leaves the notice as it was.
    const outcome = await decision.discard();
    if (outcome === 'kept') return;
    closeInterruption();
    if (outcome === 'discarded') {
      ui.exerciseSelect.focus();
      return;
    }
    // The recap shows why the discard failed, beside its own Discard.
    showRecap(surface);
    ui.discardBtn.focus();
  };
  const actions = [
    { label: 'Review the take', kind: 'primary' as const, onPress: review },
    { label: 'Discard', onPress: () => void discard() },
  ];
  const node = notice({
    kind: interruption.cause === 'tab-hidden' ? 'warning' : 'error',
    title: interruption.message,
    caption: interruption.recording
      ? undefined
      : 'The take up to that point was kept. Review it, then save or discard it.',
    body: interruption.recording
      ? recordingDownloadButton(interruption.recording, 'va-btn va-btn--secondary va-btn--dense')
      : null,
    actions,
  });
  place(
    surface,
    node,
    actionBar({ label: 'The interrupted take', discard: actions[1], recover: actions[0] }),
    'take'
  );
}

/** No pitch was read in the take: nothing is kept, the circle reads Try again, and Back to exercises returns to Idle. */
export async function endWithoutVoice(surface: PracticeSurface) {
  const { ui } = surface;
  if ((await surface.decision.discard(ui.discardBtn, false)) !== 'discarded') {
    showRecap(surface);
    ui.discardBtn.focus();
    return;
  }
  place(
    surface,
    notice({
      kind: 'warning',
      title: 'No pitch could be read in this take',
      caption:
        'Nothing was kept. The voice may have been too low, breathy or quiet to read, or Take settings may name the wrong microphone. Press Try again for another take.',
      actions: [
        {
          label: 'Back to exercises',
          kind: 'quiet',
          onPress: () => {
            closeInterruption();
            ui.exerciseSelect.focus();
          },
        },
      ],
    }),
    null,
    'no-voice'
  );
  setStartLabel(surface, 'Try again');
}
