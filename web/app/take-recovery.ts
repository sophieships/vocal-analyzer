// Offers live takes whose tab closed before they were saved, and held takes whose recap closed
// before Save or Discard. Shown once per page load below the top rail. The one take log holds
// Practice takes in both builds and recordings in the browser build; held jobs are offered only in
// the browser build.
// A take stays offered until the user saves it, or downloads it and removes it, or discards it.
import { application, device } from './application/bootstrap';
import type { HeldTake } from './application/device';
import { audioArtifact, type AudioArtifact } from './application/operations';
import { practiceTakeLog } from './practice-take-log';
import { ApplicationError } from './application/contracts';
import { createTakeRecovery, TAKE_RECORD_DELETED } from './application/take-recovery';
import type { InterruptedTake, TakeRecovery } from './application/take-recovery';
import { setControlLocked } from './shared/control-lock';
import { el, errorMessage, triggerDownload } from './shared/dom-helpers';
import { button } from './components/button';
import { notice } from './components/notice';
import { confirmRuntimeDownload } from './runtime-consent';
import { pendingDeletes } from './pending-deletes';
import { clock, dateLabel, timeLabel } from './recordings-format';

/** One offered take and what its row's buttons do. */
interface RecoverableTake {
  description: string;
  /** Null when the take cannot be analyzed; it can still be downloaded or discarded. */
  save: (() => Promise<unknown>) | null;
  download(): Promise<AudioArtifact & { filename: string }>;
  discard(): Promise<void>;
}

function describe(
  take: { startedAt: string | null; label: string | null; durationSeconds: number | null },
  ending: string
): string {
  const when = dateLabel(take.startedAt);
  const time = timeLabel(take.startedAt);
  const length = clock(take.durationSeconds);
  return (
    'A live take' +
    (take.label ? ' (' + take.label + ')' : '') +
    (when ? ' from ' + when + (time ? ', ' + time : '') : '') +
    (length ? ', ' + length + ' long,' : '') +
    ' ' +
    ending
  );
}

export function interruptedTake(take: InterruptedTake, takes: TakeRecovery): RecoverableTake {
  return {
    description: !take.savable
      ? 'An unsaved recording that this version of Vocal Analyzer cannot read was found.'
      : take.deleted
        ? describe(take, 'was found.') + ' ' + TAKE_RECORD_DELETED
        : describe(take, 'was recorded but not saved.'),
    save: take.savable && !take.deleted ? () => takes.save(take.id) : null,
    async download() {
      const file = await takes.file(take.id);
      return { ...audioArtifact(file), filename: take.savable ? 'unsaved-take.wav' : file.name };
    },
    discard: () => takes.discard(take.id),
  };
}

export function heldTake(take: HeldTake): RecoverableTake {
  return {
    description: describe(take, 'was stopped but not saved.'),
    save: () => application.submitHeldJob(take.id),
    async download() {
      return { ...(await application.jobAudio(take.id)), filename: 'unsaved-take.wav' };
    },
    discard: () => application.deleteSession(take.id),
  };
}

// A Warning notice per take: the take's Download in its body, then Save and analyze and
// Discard (Remove from this browser after a download). Discard hides the take at once with the
// undo bar and asks nothing (SYSTEM-STATES.md "Take recovery"); the take is deleted when the bar
// ends or the page is left, and a delete cut off by the page closing leaves it offered next time.
// `changed` runs when the take is hidden, shown again or deleted.
function takeRow(take: RecoverableTake, changed: () => void): HTMLElement {
  // The notice is a status region, so a message here is announced.
  const status = el('p');
  let downloaded = false;
  async function act(operation: () => Promise<string | null>) {
    const buttons = [...row.querySelectorAll('button')];
    buttons.forEach((button) => setControlLocked(button, true));
    status.textContent = '';
    try {
      const message = await operation();
      if (message === null) return;
      status.textContent = message;
    } catch (error) {
      status.textContent = errorMessage(error);
      // A take whose record the user deleted can never be saved: leave Download and Discard.
      if (error instanceof ApplicationError && error.code === 'practice_record_deleted') {
        buttons.find((button) => button.textContent === 'Save and analyze')?.remove();
      }
    } finally {
      buttons.forEach((button) => setControlLocked(button, false));
    }
  }
  const save = take.save;
  const download = button({
    label: 'Download',
    kind: 'secondary',
    dense: true,
    onPress() {
      void act(async () => {
        const artifact = await take.download();
        triggerDownload(artifact.url, artifact.filename);
        setTimeout(() => artifact.release(), 0);
        downloaded = true;
        [...row.querySelectorAll('button')].find(
          (button) => button.textContent === 'Discard'
        )!.textContent = 'Remove from this browser';
        return 'Downloaded. Remove it from this browser when you no longer need it here.';
      });
    },
  });
  const actions = [
    ...(save
      ? [
          {
            label: 'Save and analyze',
            onPress() {
              // Saving analyzes the take, so a device without the analyzer asks first. The question
              // opens before `act` disables the buttons, so this button is its opener and gets focus
              // back after Not now; the download's notice stands above the take's.
              const opener = document.activeElement;
              const agreed = confirmRuntimeDownload((node) => row.before(node));
              let declined = false;
              void act(async () => {
                if (!(await agreed)) {
                  declined = true;
                  return null;
                }
                await save();
                row.replaceWith(
                  notice({
                    kind: 'finished',
                    title: 'The take was saved',
                    caption:
                      'Its analysis is running, and it appears with your recordings when it finishes.',
                  })
                );
                return null;
              }).then(() => {
                if (declined && opener instanceof HTMLElement && opener.isConnected) opener.focus();
              });
            },
          },
        ]
      : []),
    {
      label: 'Discard',
      onPress() {
        const removed = downloaded ? 'Removed the take from this browser' : 'Discarded the take';
        status.textContent = '';
        pendingDeletes.defer({
          keys: [],
          label: 'the take',
          undoMessage: removed,
          hide() {
            if (row.contains(document.activeElement)) pendingDeletes.focusUndo();
            row.hidden = true;
            changed();
          },
          commit: () => take.discard(),
          restore() {
            row.hidden = false;
            changed();
          },
          committed() {
            row.remove();
            changed();
          },
          failed(error) {
            status.textContent = errorMessage(error);
          },
        });
      },
    },
  ];
  const row = notice({
    kind: 'warning',
    title: take.description,
    body: el('div', { children: [download, status] }),
    actions,
  });
  return row;
}

export function renderTakeRecovery(list: RecoverableTake[]): HTMLElement | null {
  if (!list.length) return null;
  const rows = el('div', { class: 'va-app-notice__rows' });
  const region = el('section', {
    class: 'va-app-notice',
    attrs: { 'aria-label': 'Unsaved recordings' },
    children: [rows],
  });
  // The region shows while any take in it does, and goes with its last take.
  const changed = () => {
    if (!rows.childElementCount) region.remove();
    else region.hidden = ![...rows.children].some((row) => !(row as HTMLElement).hidden);
  };
  for (const take of list) rows.appendChild(takeRow(take, changed));
  return region;
}

async function offerRecovery() {
  const log = await practiceTakeLog();
  const takes = createTakeRecovery(
    log,
    (...args) => application.finalizeRecording(...args),
    application
  );
  const records = await log.list(true);
  // A held job is the Practice log's own take when the log names its job or the job names the log.
  const linked = new Set(records.map((row) => row.record?.jobId));
  const logged = new Set(records.map((row) => row.id));
  const recovered = (await takes.list()).map((take) => interruptedTake(take, takes));
  if (device) {
    const held = await (await device()).heldTakes();
    recovered.push(
      ...held
        .filter((take) => !linked.has(take.id) && !(take.recordId && logged.has(take.recordId)))
        .map(heldTake)
    );
  }
  const region = renderTakeRecovery(recovered);
  if (region) document.querySelector('body > header')!.after(region);
}
void offerRecovery().catch((error) =>
  console.error('Unsaved recordings could not be checked.', error)
);
