import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { el, errorMessage } from './shared/dom-helpers';
import { settingRow } from './settings-row';

interface ReferenceControls {
  list: HTMLUListElement;
  form: HTMLFormElement;
  name: HTMLInputElement;
  file: HTMLInputElement;
  status: HTMLParagraphElement;
}
const referenceUi = {} as ReferenceControls;

// Speaker references: the enrolled voices speaker similarity compares an
// analysis against. Installed app only. Enrolling and deleting apply at once,
// outside the one-save form.
export function buildReferencesSection(main: HTMLElement) {
  referenceUi.list = el("ul", { attrs: { id: "reference-list", "aria-label": "Enrolled references" } });
  referenceUi.name = el("input", { class: "sel", attrs: {
    id: "reference-name", name: "name", type: "text", maxlength: 64, autocomplete: "off",
    placeholder: "Name", "aria-label": "Reference name" } });
  referenceUi.file = el("input", { class: "text-sm", attrs: {
    id: "reference-file", name: "file", type: "file", accept: "audio/*", "aria-label": "Reference audio" } });
  referenceUi.form = el("form", { class: "flex flex-col items-stretch gap-2 shrink-0", style: "min-width:16rem",
    attrs: { id: "reference-form" }, on: { submit: enrollReference }, children: [
      referenceUi.name, referenceUi.file,
      el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm", text: "Enroll", attrs: { type: "submit" } }),
    ] });
  referenceUi.status = el("p", { class: "set-help", attrs: { id: "reference-status", role: "status" } });
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Speaker references" }),
    el("p", { class: "set-help mb-2", text:
      "A reference is an enrolled recording of a voice. Speaker similarity compares an analysis against it when "
      + "the analysis names it, with --speaker-reference on the command line. Enrolling and deleting apply immediately." }),
    referenceUi.list,
    settingRow("Enroll a reference", "Name it and choose an audio file of the voice.", referenceUi.form),
    referenceUi.status,
  ] }));
}

function setReferenceStatus(message: string, isError = false) {
  referenceUi.status.textContent = message;
  referenceUi.status.style.color = isError ? "var(--rust)" : "";
}

function renderReferences(references: Contracts["ReferenceList"]["references"]) {
  referenceUi.list.replaceChildren(...references.filter(ref => ref && typeof ref.name === "string" && ref.name)
    .map(ref => el("li", { class: "set-row", children: [
      el("span", { class: "set-label min-w-0 truncate", text: ref.name }),
      el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text: "Delete",
        attrs: { type: "button", "aria-label": "Delete " + ref.name }, on: { click: () => deleteReference(ref.name) } }),
    ] })));
  if (references.length === 0) setReferenceStatus("No references enrolled.");
}

export async function refreshReferences() {
  let payload;
  try {
    payload = await application.listReferences();
  } catch (_err) {
    setReferenceStatus("References unavailable.", true);
    return;
  }
  renderReferences(Array.isArray(payload.references) ? payload.references : []);
}

async function deleteReference(name: string) {
  try {
    await application.deleteReference(name);
    setReferenceStatus("Reference deleted.");
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}

async function enrollReference(event: SubmitEvent) {
  event.preventDefault();
  const file = referenceUi.file.files?.[0];
  if (!referenceUi.name.value || !file) {
    setReferenceStatus("Choose a name and audio file.", true);
    return;
  }
  try {
    await application.createReference(referenceUi.name.value, file);
    referenceUi.form.reset();
    setReferenceStatus("Reference enrolled.");
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}
