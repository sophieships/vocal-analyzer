"""Node-driven unit tests for home-logic.js (the Home activity delete/merge
chain). These pin the branchy behavior that used to be inlined in home.js and
was only reachable through source assertions (#345): the two-step delete
(record then linked session), 404 tolerance on both legs, which-half failure
messaging, the auth-refusal routing (#446: 401/403 through the shared
vaAuthFetch copy pointing at Settings → Remote access), and the
orphaned-session edge (a practice record whose session_id isn't in the loaded
list resolves to null, so only the record is deleted). auth-fetch.js is loaded
first so the auth legs exercise the real shared copy, not a stub. Skips when
node is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

HOME_LOGIC_JS = Path("src/vocal_analyzer/web/static/home-logic.js")
AUTH_FETCH_JS = Path("src/vocal_analyzer/web/static/auth-fetch.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [logicPath, authPath] = process.argv.slice(2);
global.window = undefined;
// Same load order as index.html: auth-fetch.js first, so home-logic's
// deleteErrorMessage routes through the REAL shared auth copy.
vm.runInThisContext(fs.readFileSync(authPath, 'utf8'), { filename: authPath });
vm.runInThisContext(fs.readFileSync(logicPath, 'utf8'), { filename: logicPath });
const HL = globalThis.vaHomeLogic;
const AUTH_401 = globalThis.vaAuthFetch.authErrorMessage(401);
const AUTH_403 = globalThis.vaAuthFetch.authErrorMessage(403);
assert.ok(AUTH_401.includes('Settings → Remote access'), '401 copy points at Settings');
assert.ok(AUTH_403.includes('Settings → Remote access'), '403 copy points at Settings');

// ── linkedSessionId: mergedActivity's resolution rule, now named + tested ────
// A record links a session only when session_id is in the LOADED list; an
// orphan (unloaded/dangling id) resolves to null. Accepts either a set-like
// map {id: true} (mergedActivity's shape) or an array of ids.
assert.strictEqual(HL.linkedSessionId('s1', { s1: true }), 's1', 'loaded id links');
assert.strictEqual(HL.linkedSessionId('s1', ['s1', 's2']), 's1', 'array form works');
assert.strictEqual(
  HL.linkedSessionId('s-gone', { s1: true }), null,
  'ORPHAN: a session_id not in the loaded list resolves to null (only the ' +
  'record is deletable — the unloaded/analyzing session survives)'
);
assert.strictEqual(HL.linkedSessionId('s-gone', ['s1']), null, 'array orphan -> null');
assert.strictEqual(HL.linkedSessionId(null, { s1: true }), null, 'no session_id -> null');
assert.strictEqual(HL.linkedSessionId('s1', null), null, 'no loaded ids -> null');

// ── httpError: throwable Error carrying the HTTP status (#446) ──────────────
const he = HL.httpError(403);
assert.ok(he instanceof Error, 'httpError builds an Error');
assert.strictEqual(he.status, 403, 'status rides on the error');
assert.strictEqual(he.message, 'HTTP 403');

// ── deleteErrorMessage: auth first, then which-half wording ──────────────────
assert.strictEqual(
  HL.deleteErrorMessage(false), "Couldn't delete the practice entry — try again."
);
assert.ok(
  HL.deleteErrorMessage(true).startsWith('Removed the practice entry, but its full analysis'),
  'record-gone partial failure blames the analysis leg, not the entry'
);
// Auth refusals win over BOTH generic messages — retrying a refused key is
// doomed, so the copy must point at the fix (Settings → Remote access, #446).
assert.strictEqual(HL.deleteErrorMessage(false, 401), AUTH_401, '401 routes to auth copy');
assert.strictEqual(HL.deleteErrorMessage(true, 401), AUTH_401, '401 wins even mid-chain');
assert.strictEqual(HL.deleteErrorMessage(false, 403), AUTH_403, '403 routes to auth copy');
assert.strictEqual(HL.deleteErrorMessage(true, 403), AUTH_403, '403 wins even mid-chain');
assert.ok(
  HL.deleteErrorMessage(false, 500).startsWith("Couldn't delete"),
  'non-auth statuses keep the generic copy'
);

// ── deletePracticeChain: injected fetchFn records calls; responses configurable
const api = {
  deletePracticeRecord: function (id) { return '/practice-records/' + id; },
  deleteSession: function (id) { return '/sessions/' + id; },
};
function resp(status) { return Promise.resolve({ ok: status < 400, status: status }); }
function rejectingFetch() { return Promise.reject(new Error('network down')); }
function recorder(plan) {
  // plan: array of responses (or 'reject') to return in call order.
  var calls = [];
  var i = 0;
  function fetchFn(url, opts) {
    calls.push({ url: url, method: opts.method });
    var next = plan[i++];
    return next === 'reject' ? rejectingFetch() : resp(next);
  }
  fetchFn.calls = calls;
  return fetchFn;
}
const rec = { id: 'r1' };

(async function () {
  // both-succeed: record 200 then session 200 -> two DELETEs, resolves
  var f1 = recorder([200, 200]);
  var out1 = await HL.deletePracticeChain(f1, api, rec, 's1');
  assert.deepStrictEqual(out1, { recordDeleted: true }, 'both-succeed resolves');
  assert.deepStrictEqual(
    f1.calls,
    [
      { url: '/practice-records/r1', method: 'DELETE' },
      { url: '/sessions/s1', method: 'DELETE' },
    ],
    'record first, then linked session'
  );

  // record-404-tolerated: 404 on the record is success, chain proceeds
  var f2 = recorder([404, 200]);
  var out2 = await HL.deletePracticeChain(f2, api, rec, 's1');
  assert.deepStrictEqual(out2, { recordDeleted: true }, 'record 404 tolerated');
  assert.strictEqual(f2.calls.length, 2, 'still deletes the linked session');

  // session-404-tolerated: 404 on the session leg is success
  var f3 = recorder([200, 404]);
  var out3 = await HL.deletePracticeChain(f3, api, rec, 's1');
  assert.deepStrictEqual(out3, { recordDeleted: true }, 'session 404 tolerated');

  // orphaned-session edge: sessionId=null -> ONLY the record is deleted, the
  // session leg never runs (the unloaded session is left untouched).
  var f4 = recorder([200]);
  var out4 = await HL.deletePracticeChain(f4, api, rec, null);
  assert.deepStrictEqual(out4, { recordDeleted: true }, 'orphan: record-only succeeds');
  assert.deepStrictEqual(
    f4.calls, [{ url: '/practice-records/r1', method: 'DELETE' }],
    'orphan: no session DELETE is issued'
  );

  // record-fails-stop: a non-404 error on the record leg stops the chain
  // (no session DELETE) and reports the entry failure (recordDeleted false).
  var f5 = recorder([500, 200]);
  var err5 = await HL.deletePracticeChain(f5, api, rec, 's1').then(
    function () { throw new Error('should have rejected'); },
    function (e) { return e; }
  );
  assert.strictEqual(err5.recordDeleted, false, 'record leg failed -> recordDeleted false');
  assert.strictEqual(err5.status, 500, 'failing leg status rides on the rejection');
  assert.strictEqual(
    err5.message, "Couldn't delete the practice entry — try again.", 'entry-failed message'
  );
  assert.strictEqual(f5.calls.length, 1, 'session DELETE never runs when the record fails');

  // record-fails via network rejection is treated the same (no status)
  var f5b = recorder(['reject']);
  var err5b = await HL.deletePracticeChain(f5b, api, rec, 's1').catch(function (e) { return e; });
  assert.strictEqual(err5b.recordDeleted, false, 'network reject on record -> entry failure');
  assert.strictEqual(err5b.status, undefined, 'network error carries no HTTP status');

  // session-fails-partial-message: record ok, session non-404 error -> the
  // partial-failure message (the entry IS gone; blame the analysis leg).
  var f6 = recorder([200, 500]);
  var err6 = await HL.deletePracticeChain(f6, api, rec, 's1').catch(function (e) { return e; });
  assert.strictEqual(err6.recordDeleted, true, 'record gone -> recordDeleted true');
  assert.strictEqual(err6.status, 500, 'session-leg status rides on the rejection');
  assert.ok(
    err6.message.startsWith('Removed the practice entry, but its full analysis'),
    'partial failure blames the analysis, not the entry'
  );
  assert.strictEqual(err6.cause.message, 'HTTP 500', 'original cause preserved for logging');

  // AUTH 401 on the record leg: nothing was deleted, and the message points at
  // Settings → Remote access instead of a doomed "try again" (#446). The
  // caller must NOT prune the row: recordDeleted is false.
  var f7 = recorder([401]);
  var err7 = await HL.deletePracticeChain(f7, api, rec, 's1').catch(function (e) { return e; });
  assert.strictEqual(err7.recordDeleted, false, '401: nothing deleted, no prune');
  assert.strictEqual(err7.status, 401, '401 rides on the rejection');
  assert.strictEqual(err7.message, AUTH_401, '401 uses the shared Settings-pointing copy');
  assert.strictEqual(f7.calls.length, 1, '401 on the record stops the chain');

  // AUTH 403 on the session leg: the record IS gone (partial), but the message
  // still routes to the shared auth copy — the analysis leg failed because the
  // key was refused, and only fixing the key can complete the delete.
  var f8 = recorder([200, 403]);
  var err8 = await HL.deletePracticeChain(f8, api, rec, 's1').catch(function (e) { return e; });
  assert.strictEqual(err8.recordDeleted, true, '403 mid-chain: the record leg DID run');
  assert.strictEqual(err8.status, 403, '403 rides on the rejection');
  assert.strictEqual(err8.message, AUTH_403, '403 uses the shared Settings-pointing copy');

  // ── recordingsStatus: the Recordings list's polite live-region line ─────────
  // Pluralizes the noun, floors the count, and stamps the refresh time as HH:MM.
  // A local-component Date keeps getHours/getMinutes timezone-independent.
  const noon = new Date(2026, 0, 1, 9, 5);   // 09:05 local
  assert.strictEqual(
    HL.recordingsStatus(6, noon), '6 recordings, updated 09:05', 'plural + zero-padded time'
  );
  assert.strictEqual(
    HL.recordingsStatus(1, noon), '1 recording, updated 09:05', 'singular for exactly one'
  );
  assert.strictEqual(
    HL.recordingsStatus(0, noon), '0 recordings, updated 09:05', 'empty list is plural'
  );
  const late = new Date(2026, 0, 1, 23, 40); // 23:40 local
  assert.strictEqual(
    HL.recordingsStatus(12, late), '12 recordings, updated 23:40', 'afternoon time not padded away'
  );
  assert.strictEqual(
    HL.recordingsStatus(-3, noon), '0 recordings, updated 09:05', 'garbage count floors to 0'
  );

  console.log('OK');
})().catch(function (e) {
  console.error(e && e.stack ? e.stack : e);
  process.exit(1);
});
"""


@pytest.mark.requires_node
def test_home_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(HOME_LOGIC_JS), str(AUTH_FETCH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
