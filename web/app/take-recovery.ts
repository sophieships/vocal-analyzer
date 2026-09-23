// Offers live takes whose tab closed before they were saved. Shown once per page load
// below the top rail, in the browser build only. A take stays offered until the user saves
// it, or downloads it and removes it, or discards it.
import { device } from './application/bootstrap';
import type { InterruptedTake, TakeRecovery } from './worker/live-capture';
import { el, errorMessage, triggerDownload } from './dom-helpers';
import { clock, dateLabel } from './recordings-format';

function describe(take: InterruptedTake): string {
  if (!take.savable) return "An unsaved recording that this version of Vocal Analyzer cannot read was found.";
  const when = dateLabel(take.startedAt);
  const time = take.startedAt ? new Date(take.startedAt).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : null;
  return "A live take" + (take.label ? " (" + take.label + ")" : "")
    + (when ? " from " + when + (time ? ", " + time : "") : "")
    + ", " + clock(take.durationSeconds) + " long, was recorded but not saved.";
}

// `discarded` runs after the take is deleted; a saved take leaves a confirmation in its row.
function takeRow(take: InterruptedTake, takes: TakeRecovery, discarded: () => void): HTMLElement {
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
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }
  const save = el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Save and analyze", attrs: { type: "button" },
    on: { click() { void act(async () => {
      await takes.save(take.id);
      row.replaceChildren(el("p", { class: "text-sm", attrs: { role: "status" },
        text: "The take was saved. Its analysis is running, and it appears with your recordings when it finishes." }));
      return null;
    }); } } });
  const download = el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Download", attrs: { type: "button" },
    on: { click() { void act(async () => {
      const file = await takes.file(take.id);
      const url = URL.createObjectURL(file);
      triggerDownload(url, take.savable ? "unsaved-take.wav" : file.name);
      setTimeout(() => URL.revokeObjectURL(url), 0);
      downloaded = true;
      remove.textContent = "Remove from this browser";
      return "Downloaded. Remove it from this browser when you no longer need it here.";
    }); } } });
  const remove = el("button", { class: "btn-ghost rounded-lg px-3 h-8 text-xs", text: "Discard", attrs: { type: "button" },
    on: { click() {
      if (!downloaded && !window.confirm("Delete this recording permanently? It has not been saved or downloaded.")) return;
      void act(async () => { await takes.discard(take.id); discarded(); return null; });
    } } });
  if (take.savable) buttons.push(save);
  buttons.push(download, remove);
  const row = el("div", { class: "flex flex-wrap items-center gap-3 py-2", children: [
    el("p", { class: "text-sm", text: describe(take) }), ...buttons, status,
  ] });
  return row;
}

export function renderTakeRecovery(takes: TakeRecovery, list: InterruptedTake[]): HTMLElement | null {
  if (!list.length) return null;
  const rows = el("div");
  const region = el("section", { class: "max-w-[1180px] mx-auto px-6 py-3", attrs: { "aria-label": "Unsaved recordings" }, children: [rows] });
  for (const take of list) {
    const row = takeRow(take, takes, () => {
      row.remove();
      if (!rows.childElementCount) region.remove();
    });
    rows.appendChild(row);
  }
  return region;
}

if (device) {
  device().then(async operations => {
    const region = renderTakeRecovery(operations.takes, await operations.takes.list());
    if (region) document.querySelector("body > header")!.after(region);
  }).catch(error => console.error("Unsaved recordings could not be checked.", error));
}
