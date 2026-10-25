// Offers live takes whose tab closed before they were saved, and held takes whose recap closed
// before Save or Discard. Shown once per page load below the top rail. Practice takes are offered in
// both builds; held jobs and other live takes are offered only in the browser build.
// A take stays offered until the user saves it, or downloads it and removes it, or discards it.
import { application, device } from './application/bootstrap';
import type { HeldTake } from './application/device';
import { audioArtifact, type AudioArtifact } from './application/operations';
import { practiceTakeLog } from './storage/takes';
import { ApplicationError } from './application/contracts';
import { createTakeRecovery, TAKE_RECORD_DELETED } from './worker/take-recovery';
import type { InterruptedTake, TakeRecovery } from './worker/take-recovery';
import { el, errorMessage, triggerDownload } from './shared/dom-helpers';
import { clock, dateLabel } from './recordings-format';

/** One offered take and what its row's buttons do. */
export interface RecoverableTake {
  description: string;
  /** Null when the take cannot be analyzed; it can still be downloaded or discarded. */
  save: (() => Promise<unknown>) | null;
  download(): Promise<AudioArtifact & { filename: string }>;
  discard(): Promise<void>;
}

function describe(take: { startedAt: string | null; label: string | null; durationSeconds: number | null }, ending: string): string {
  const when = dateLabel(take.startedAt);
  const time = take.startedAt ? new Date(take.startedAt).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : null;
  const length = clock(take.durationSeconds);
  return "A live take" + (take.label ? " (" + take.label + ")" : "")
    + (when ? " from " + when + (time ? ", " + time : "") : "")
    + (length ? ", " + length + " long," : "") + " " + ending;
}

export function interruptedTake(take: InterruptedTake, takes: TakeRecovery): RecoverableTake {
  return {
    description: !take.savable ? "An unsaved recording that this version of Vocal Analyzer cannot read was found."
      : take.deleted ? describe(take, "was found.") + " " + TAKE_RECORD_DELETED
        : describe(take, "was recorded but not saved."),
    save: take.savable && !take.deleted ? () => takes.save(take.id) : null,
    async download() {
      const file = await takes.file(take.id);
      return { ...audioArtifact(file), filename: take.savable ? "unsaved-take.wav" : file.name };
    },
    discard: () => takes.discard(take.id),
  };
}

export function heldTake(take: HeldTake): RecoverableTake {
  return {
    description: describe(take, "was stopped but not saved."),
    save: () => application.submitHeldJob(take.id),
    async download() { return { ...await application.jobAudio(take.id), filename: "unsaved-take.wav" }; },
    discard: () => application.deleteSession(take.id),
  };
}

// `discarded` runs after the take is deleted; a saved take leaves a confirmation in its row.
function takeRow(take: RecoverableTake, discarded: () => void): HTMLElement {
  const status = el("p", { class: "text-xs text-fog2", attrs: { role: "status" } });
  const buttons: HTMLButtonElement[] = [];
  let downloaded = false;
  async function act(operation: () => Promise<string | null>) {
    buttons.forEach(button => { button.disabled = true; });
    status.textContent = "";
    try {
      const message = await operation();
      if (message === null) return;
      status.textContent = message;
    } catch (error) {
      status.textContent = errorMessage(error);
      // A take whose record the user deleted can never be saved: leave Download and Discard.
      if (error instanceof ApplicationError && error.code === "practice_record_deleted") saveButton?.remove();
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }
  const save = take.save;
  const saveButton = save && el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Save and analyze", attrs: { type: "button" },
    on: { click() { void act(async () => {
      await save();
      row.replaceChildren(el("p", { class: "text-sm", attrs: { role: "status" },
        text: "The take was saved. Its analysis is running, and it appears with your recordings when it finishes." }));
      return null;
    }); } } });
  if (saveButton) buttons.push(saveButton);
  const download = el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Download", attrs: { type: "button" },
    on: { click() { void act(async () => {
      const artifact = await take.download();
      triggerDownload(artifact.url, artifact.filename);
      setTimeout(() => artifact.release(), 0);
      downloaded = true;
      remove.textContent = "Remove from this browser";
      return "Downloaded. Remove it from this browser when you no longer need it here.";
    }); } } });
  const remove = el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Discard", attrs: { type: "button" },
    on: { click() {
      if (!downloaded && !window.confirm("Delete this recording permanently? It has not been saved or downloaded.")) return;
      void act(async () => { await take.discard(); discarded(); return null; });
    } } });
  buttons.push(download, remove);
  const row = el("div", { class: "flex flex-wrap items-center gap-3 py-2", children: [
    el("p", { class: "text-sm", text: take.description }), ...buttons, status,
  ] });
  return row;
}

export function renderTakeRecovery(list: RecoverableTake[]): HTMLElement | null {
  if (!list.length) return null;
  const rows = el("div");
  const region = el("section", { class: "max-w-[1180px] mx-auto px-6 py-3", attrs: { "aria-label": "Unsaved recordings" }, children: [rows] });
  for (const take of list) {
    const row = takeRow(take, () => {
      row.remove();
      if (!rows.childElementCount) region.remove();
    });
    rows.appendChild(row);
  }
  return region;
}

async function offerRecovery() {
  const log = await practiceTakeLog();
  const takes = createTakeRecovery(log, (...args) => application.finalizeRecording(...args), application);
  const records = await log.list(true);
  // A held job is the Practice log's own take when the log names its job or the job names the log.
  const linked = new Set(records.map(row => row.record?.jobId));
  const logged = new Set(records.map(row => row.id));
  const recovered = (await takes.list()).map(take => interruptedTake(take, takes));
  if (device) {
    const operations = await device();
    const [interrupted, held] = await Promise.all([operations.takes.list(), operations.heldTakes()]);
    recovered.push(...interrupted.map(take => interruptedTake(take, operations.takes)),
      ...held.filter(take => !linked.has(take.id) && !(take.recordId && logged.has(take.recordId))).map(heldTake));
  }
  const region = renderTakeRecovery(recovered);
  if (region) document.querySelector('body > header')!.after(region);
}
void offerRecovery().catch(error => console.error('Unsaved recordings could not be checked.', error));
