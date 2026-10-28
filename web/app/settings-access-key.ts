import * as authApi from './shared/auth-fetch';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import { el } from './shared/dom-helpers';
import { settingRow } from './settings-row';

// The Remote access section's row: the shared-secret key for a tailnet-served server, stored on
// this device only. `changed` runs after the key changes.
export function accessKeyRow(changed: () => void) {
  const status = el("p", { class: "va-caption", text: "" });
  const input = el("input", { class: "sel", attrs: {
    type: "password", autocomplete: "off", autocapitalize: "none",
    spellcheck: "false", placeholder: "Paste your access key",
    "aria-label": "Remote access key" },
    on: { change: function () { onAuthKeyChange(status, this.value); changed(); } } });
  const root = settingRow("Access key",
    "Only needed when this server is exposed to your tailnet with a shared "
    + "secret (VOCAL_WEB_SECRET). Paste the same key here so uploads, saves, "
    + "and deletes are allowed from this device. Stored on this device only; "
    + "leave blank on a localhost server.",
    el("div", { class: "va-setting__stack", children: [input, status] }));
  return { root, input, status };
}

// Remote access key: client-local and self-persisting, outside the one-save form.
function onAuthKeyChange(statusEl: HTMLElement, value: string) {
  if (!authApi) return;
  authApi.setKey(window, value);
  if (!(value && value.trim())) {
    setAuthStatus(statusEl, "Cleared on this device.");
    return;
  }
  // Verify, don't just store: an unconditional "Saved." leaves a wrong key
  // falsely green with no surface anywhere saying so. POST /auth/check is a
  // server-side no-op that the write guard covers like any real write — the
  // fetch wrapper attaches the just-stored key, so a 200 proves this key
  // works and a 401/403 proves it doesn't. On a server with no guard it
  // returns 200 for anything, which reads as "writes accepted" — still true.
  setAuthStatus(statusEl, "Checking the key…");
  application.checkAuth().then(function () {
    setAuthStatus(statusEl, "Key accepted — saved on this device.");
  }).catch(function (error: unknown) {
    const status = error instanceof ApplicationError ? error.status : undefined;
    setAuthStatus(statusEl, status === 401 || status === 403
      ? "This server refused that key — check it and paste it again."
      : status ? "Saved on this device — couldn't verify it (HTTP " + status + ")."
      : "Saved on this device — couldn't reach the server to verify it.");
  });
}

function setAuthStatus(statusEl: HTMLElement, msg: string) {
  statusEl.textContent = msg;
}

// Reflect the stored key and whether the server requires one. Failure to read
// /auth (offline, old server) is non-fatal — the field still works. Resolves with whether the
// server requires a key, or null when /auth could not be read.
export function loadAuthStatus(input: HTMLInputElement, statusEl: HTMLElement): Promise<boolean | null> {
  input.value = authApi.getKey(window) || "";
  return application.authStatus()
    .catch(function () { return null; })
    .then(function (data) {
      if (data && data.required) {
        setAuthStatus(statusEl, authApi.getKey(window)
          ? "This server requires a key — set on this device."
          : "This server requires a key — paste it to enable saving.");
      } else if (data) {
        setAuthStatus(statusEl, "This server doesn't require a key.");
      }
      return data ? data.required === true : null;
    });
}
