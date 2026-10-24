import * as authApi from './shared/auth-fetch';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';

// Remote access key: client-local and self-persisting, outside the one-save form.
export function onAuthKeyChange(statusEl: HTMLElement, value: string) {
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
// /auth (offline, old server) is non-fatal — the field still works.
export function loadAuthStatus(input: HTMLInputElement, statusEl: HTMLElement) {
  if (!authApi) return;
  input.value = authApi.getKey(window) || "";
  application.authStatus()
    .catch(function () { return null; })
    .then(function (data) {
      if (data && data.required) {
        setAuthStatus(statusEl, authApi.getKey(window)
          ? "This server requires a key — set on this device."
          : "This server requires a key — paste it to enable saving.");
      } else if (data) {
        setAuthStatus(statusEl, "This server doesn't require a key.");
      }
    });
}
