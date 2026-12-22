import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { button } from './components/button';
import { pendingDeletes } from './pending-deletes';
import { el, errorMessage } from './shared/dom-helpers';
import { settingRow } from './settings-row';

interface ReferenceControls {
  group: HTMLDivElement;
  enroll: HTMLElement;
  unavailable: HTMLParagraphElement;
  list: HTMLUListElement;
  form: HTMLFormElement;
  name: HTMLInputElement;
  file: HTMLInputElement;
  fileName: HTMLSpanElement;
  status: HTMLParagraphElement;
}
const referenceUi = {} as ReferenceControls;
type References = Contracts['ReferenceList']['references'];
// The last list read; a reference whose delete is pending stays off the screen.
let shownReferences: References = [];
const referenceKey = (name: string) => 'reference:' + name;

// Speaker references: the enrolled voices speaker similarity compares an analysis against.
// Inside Analysis defaults, unless the capability report says no control can use a reference yet
// (showReferences). Enrolling applies at once; a delete is sent when its undo bar ends.
export function buildReferencesSection(): HTMLElement {
  referenceUi.list = el('ul', {
    attrs: { id: 'reference-list', 'aria-label': 'Enrolled references' },
  });
  referenceUi.name = el('input', {
    class: 'sel',
    attrs: {
      id: 'reference-name',
      name: 'name',
      type: 'text',
      maxlength: 64,
      autocomplete: 'off',
      placeholder: 'Name',
      'aria-label': 'Reference name',
    },
  });
  // The native input stays labeled in the DOM, visually hidden; the button opens its picker.
  referenceUi.file = el('input', {
    class: 'va-visually-hidden',
    attrs: {
      id: 'reference-file',
      name: 'file',
      type: 'file',
      accept: 'audio/*',
      'aria-label': 'Reference audio',
      tabindex: -1,
    },
    on: { change: showChosenFile },
  });
  referenceUi.fileName = el('span', { class: 'va-caption', attrs: { id: 'reference-file-name' } });
  const choose = button({
    label: 'Choose audio file',
    kind: 'secondary',
    dense: true,
    onPress: () => referenceUi.file.click(),
  });
  choose.setAttribute('aria-describedby', 'reference-file-name');
  referenceUi.form = el('form', {
    class: 'va-setting__stack',
    attrs: { id: 'reference-form' },
    on: {
      submit: (event) => {
        void enrollReference(event);
      },
    },
    children: [
      referenceUi.name,
      el('div', {
        class: 'va-setting__control',
        children: [referenceUi.file, choose, referenceUi.fileName],
      }),
      el('button', {
        class: 'va-btn va-btn--secondary va-btn--dense',
        text: 'Enroll',
        attrs: { type: 'submit' },
      }),
    ],
  });
  referenceUi.status = el('p', {
    class: 'va-caption',
    attrs: { id: 'reference-status', role: 'status' },
  });
  referenceUi.enroll = settingRow('Enroll a reference', null, referenceUi.form);
  referenceUi.unavailable = el('p', {
    class: 'va-caption',
    text: 'Enrolling needs speaker similarity, which is not installed on this computer.',
  });
  referenceUi.group = el('div', {
    class: 'va-settings__group',
    children: [
      el('h3', { class: 'va-setting__label', text: 'Speaker references' }),
      referenceUi.list,
      referenceUi.enroll,
      referenceUi.unavailable,
      referenceUi.status,
    ],
  });
  return referenceUi.group;
}

// Shows the section and reads the list when a control can use a reference; otherwise hides the
// section and leaves the stored references as they are. Without the speaker similarity package and
// model, a sentence replaces the form and the enrolled references stay listed.
export function showReferences(shown: boolean, canEnroll: boolean) {
  referenceUi.group.hidden = !shown;
  referenceUi.enroll.hidden = !canEnroll;
  referenceUi.unavailable.hidden = canEnroll;
  if (shown) void refreshReferences();
}

function showChosenFile() {
  referenceUi.fileName.textContent = referenceUi.file.files?.[0]?.name ?? '';
}

function setReferenceStatus(message: string, isError = false) {
  referenceUi.status.textContent = message;
  referenceUi.status.style.color = isError ? 'var(--error-ink)' : '';
}

function renderReferences(references: References) {
  shownReferences = references;
  referenceUi.list.replaceChildren(
    ...references
      .filter(
        (ref) =>
          ref &&
          typeof ref.name === 'string' &&
          ref.name &&
          !pendingDeletes.isPending(referenceKey(ref.name))
      )
      .map((ref) => {
        const remove = button({
          label: 'Delete',
          kind: 'secondary',
          dense: true,
          onPress: () => deleteReference(ref.name),
        });
        remove.setAttribute('aria-label', 'Delete ' + ref.name);
        return el('li', {
          class: 'va-setting',
          children: [el('span', { class: 'va-setting__label', text: ref.name }), remove],
        });
      })
  );
}

async function refreshReferences() {
  let payload;
  try {
    payload = await application.listReferences();
  } catch {
    setReferenceStatus('References unavailable.', true);
    return;
  }
  renderReferences(Array.isArray(payload.references) ? payload.references : []);
}

// SETTINGS.md "Destructive actions": the row goes at once with the undo bar, and the delete is
// sent when the bar ends or Settings is left.
function deleteReference(name: string) {
  const rows = referenceUi.list.children;
  const index = Array.from(rows).findIndex((row) => row.contains(document.activeElement));
  setReferenceStatus('');
  pendingDeletes.defer({
    keys: [referenceKey(name)],
    label: name,
    hide() {
      renderReferences(shownReferences);
      if (index >= 0) pendingDeletes.focusRowAt(rows, index);
    },
    commit: () => application.deleteReference(name),
    restore() {
      renderReferences(shownReferences);
    },
    committed() {
      setReferenceStatus('Reference deleted.');
      void refreshReferences();
    },
    failed(err) {
      setReferenceStatus(errorMessage(err), true);
    },
  });
}

async function enrollReference(event: SubmitEvent) {
  event.preventDefault();
  const file = referenceUi.file.files?.[0];
  if (!referenceUi.name.value || !file) {
    setReferenceStatus('Choose a name and audio file.', true);
    return;
  }
  try {
    await application.createReference(referenceUi.name.value, file);
    referenceUi.form.reset();
    showChosenFile();
    setReferenceStatus('Reference enrolled.');
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}
