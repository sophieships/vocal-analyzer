// Drives Practice's Take settings the way a person does: the transport's Settings button opens the
// sheet, a press on an option in one of its groups chooses it, and Close shuts the sheet.
// Shared by the jsdom flow fixture and the node test fixture.

export function settingsButton(window) {
  return window.document.querySelector('.va-transport button[aria-label="Take settings"]');
}

// Opens Take settings and returns the sheet.
export async function openTakeSettings(window, click) {
  await click(settingsButton(window));
  const sheet = window.document.querySelector('.va-sheet[aria-label="Take settings"]');
  if (!sheet) throw new Error('Take settings did not open');
  return sheet;
}

export async function closeTakeSettings(window, click) {
  await click(
    window.document.querySelector(
      '.va-sheet[aria-label="Take settings"] button[aria-label="Close"]'
    )
  );
}

// Opens Take settings, presses `label` in the group named `group` ("Feedback", "Show"), and closes it.
export async function chooseSetting(window, group, label, click) {
  const sheet = await openTakeSettings(window, click);
  const option = [...sheet.querySelectorAll(`[role="group"][aria-label="${group}"] button`)].find(
    (button) => button.textContent === label
  );
  if (!option) throw new Error(`no "${label}" option in Take settings' ${group}`);
  await click(option);
  await closeTakeSettings(window, click);
}
