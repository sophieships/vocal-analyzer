import * as authApi from './shared/auth-fetch';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import { el } from './shared/dom-helpers';
import { createMachine, type Effects } from './shared/machine';
import { settingRow } from './settings-row';

// The key check's lifecycle. `idle` means the key has not changed on this page, so the status line
// keeps what `loadAuthStatus` wrote.
type Answer = { kind: "accepted" } | { kind: "refused" } | { kind: "unverified"; status: number | null };
type KeyCheck = { kind: "idle" } | { kind: "cleared" } | { kind: "checking"; key: string } | Answer;
type KeyEvent = { type: "changed"; key: string } | { type: "answered"; answer: Answer };

function step(state: KeyCheck, event: KeyEvent): KeyCheck {
  if (event.type === "changed") return event.key ? { kind: "checking", key: event.key } : { kind: "cleared" };
  return state.kind === "checking" ? event.answer : state;
}

// Pasting the key being checked again keeps that check: its answer is for the stored key.
function same(a: KeyCheck, b: KeyCheck) {
  return a.kind === b.kind && (a.kind !== "checking" || b.kind !== "checking" || a.key === b.key);
}

// Verify, don't just store: an unconditional "Saved." leaves a wrong key falsely green with no
// surface anywhere saying so. POST /auth/check is a server-side no-op that the write guard covers
// like any real write — the fetch wrapper attaches the stored key, so a 200 proves this key works
// and a 401/403 proves it doesn't. On a server with no guard it returns 200 for anything, which
// reads as "writes accepted" — still true.
function enter(state: KeyCheck, { dispatch }: Effects<KeyEvent>) {
  if (state.kind !== "checking") return;
  application.checkAuth().then(function () {
    dispatch({ type: "answered", answer: { kind: "accepted" } });
  }, function (error: unknown) {
    const status = error instanceof ApplicationError ? error.status : undefined;
    dispatch({ type: "answered", answer: status === 401 || status === 403
      ? { kind: "refused" } : { kind: "unverified", status: status || null } });
  });
}

function statusText(state: KeyCheck): string | null {
  switch (state.kind) {
    case "idle": return null;
    case "cleared": return "Cleared on this device.";
    case "checking": return "Checking the key…";
    case "accepted": return "Key accepted — saved on this device.";
    case "refused": return "This server refused that key — check it and paste it again.";
    case "unverified": return state.status
      ? "Saved on this device — couldn't verify it (HTTP " + state.status + ")."
      : "Saved on this device — couldn't reach the server to verify it.";
  }
}

// The Remote access section's row: the shared-secret key for a tailnet-served server, stored on
// this device only and outside the one-save form. `changed` runs after the key changes.
export function accessKeyRow(changed: () => void) {
  const status = el("p", { class: "va-caption", text: "" });
  const check = createMachine<KeyCheck, KeyEvent>({ initial: { kind: "idle" }, step, same, enter });
  check.subscribe(function (state) {
    const text = statusText(state);
    if (text !== null) setAuthStatus(status, text);
  });
  const input = el("input", { class: "sel", attrs: {
    type: "password", autocomplete: "off", autocapitalize: "none",
    spellcheck: "false", placeholder: "Paste your access key",
    "aria-label": "Remote access key" },
    on: { change: function () {
      authApi.setKey(window, this.value);
      check.dispatch({ type: "changed", key: this.value.trim() });
      changed();
    } } });
  const root = settingRow("Access key",
    "Only needed when this server is exposed to your tailnet with a shared "
    + "secret (VOCAL_WEB_SECRET). Paste the same key here so uploads, saves, "
    + "and deletes are allowed from this device. Stored on this device only; "
    + "leave blank on a localhost server.",
    el("div", { class: "va-setting__stack", children: [input, status] }));
  return { root, input, status };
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
