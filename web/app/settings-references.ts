import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { button } from './components/button';
import { el, errorMessage } from './shared/dom-helpers';
import { settingRow } from './settings-row';

interface ReferenceControls {
  list: HTMLUListElement;
  form: HTMLFormElement;
  name: HTMLInputElement;
  file: HTMLInputElement;
  fileName: HTMLSpanElement;
  status: HTMLParagraphElement;
}
const referenceUi = {} as ReferenceControls;

// Speaker references: the enrolled voices speaker similarity compares an analysis against.
// Installed app only, inside Analysis defaults. Enrolling and deleting apply at once.
export function buildReferencesSection(): HTMLElement {
  referenceUi.list = el("ul", { attrs: { id: "reference-list", "aria-label": "Enrolled references" } });
  referenceUi.name = el("input", { class: "sel", attrs: {
    id: "reference-name", name: "name", type: "text", maxlength: 64, autocomplete: "off",
    placeholder: "Name", "aria-label": "Reference name" } });
  // The native input stays labelled in the DOM, visually hidden; the button opens its picker.
  referenceUi.file = el("input", { class: "sr-only", attrs: {
    id: "reference-file", name: "file", type: "file", accept: "audio/*", "aria-label": "Reference audio", tabindex: -1 },
    on: { change: showChosenFile } });
  referenceUi.fileName = el("span", { class: "va-caption", attrs: { id: "reference-file-name" } });
  const choose = button({ label: "Choose audio file", kind: "secondary", dense: true, onPress: () => referenceUi.file.click() });
  choose.setAttribute("aria-describedby", "reference-file-name");
  referenceUi.form = el("form", { class: "va-setting__stack",
    attrs: { id: "reference-form" }, on: { submit: enrollReference }, children: [
      referenceUi.name,
      el("div", { class: "va-setting__control", children: [referenceUi.file, choose, referenceUi.fileName] }),
      el("button", { class: "va-btn va-btn--secondary va-btn--dense", text: "Enroll", attrs: { type: "submit" } }),
    ] });
  referenceUi.status = el("p", { class: "va-caption", attrs: { id: "reference-status", role: "status" } });
  return el("div", { class: "va-settings__group", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("h3", { class: "va-setting__label", text: "Speaker references" }),
    el("p", { class: "va-caption", text:
      "A reference is an enrolled recording of a voice. Speaker similarity compares an analysis against it when "
      + "the analysis names it, with --speaker-reference on the command line. Enrolling and deleting apply immediately." }),
    referenceUi.list,
    settingRow("Enroll a reference", "Name it and choose an audio file of the voice.", referenceUi.form),
    referenceUi.status,
  ] });
}

function showChosenFile() {
  referenceUi.fileName.textContent = referenceUi.file.files?.[0]?.name ?? "";
}

function setReferenceStatus(message: string, isError = false) {
  referenceUi.status.textContent = message;
  referenceUi.status.style.color = isError ? "var(--rust)" : "";
}

function renderReferences(references: Contracts["ReferenceList"]["references"]) {
  referenceUi.list.replaceChildren(...references.filter(ref => ref && typeof ref.name === "string" && ref.name)
    .map(ref => {
      const remove = button({ label: "Delete", kind: "secondary", dense: true, onPress: () => deleteReference(ref.name) });
      remove.setAttribute("aria-label", "Delete " + ref.name);
      return el("li", { class: "va-setting", children: [el("span", { class: "va-setting__label", text: ref.name }), remove] });
    }));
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
    showChosenFile();
    setReferenceStatus("Reference enrolled.");
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}
