// jsdom harness for Studio's Player (web/app/components/player.ts) and the Timeline header's
// Zoom (web/app/studio/timeline-head.ts). Each case runs in a fresh window and reports what it
// observed; tests/test_web/test_studio_player_dom.py asserts on the printed JSON.

import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM } from "jsdom";

import { bundleModule } from "./module-entry.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, "..", "..", "src/vocal_analyzer/web/static");
const bundle = (await bundleModule({ contents: [
  "export {player} from './web/app/components/player';",
  "export {renderTimelineHead} from './web/app/studio/timeline-head';",
  "export {prefs} from './web/app/prefs';",
].join("\n") }, "playerModule")).toString();

function fresh() {
  const dom = new JSDOM("<!doctype html><html><body></body></html>",
    { url: pathToFileURL(STATIC_DIR).href, runScripts: "dangerously", pretendToBeVisual: true });
  const script = dom.window.document.createElement("script");
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  return { window: dom.window, doc: dom.window.document, modules: dom.window.playerModule };
}

function mountPlayer(modules, doc, calls) {
  const ui = modules.player({
    clock: (s) => Math.floor(s / 60) + ":" + String(Math.round(s) % 60).padStart(2, "0"),
    keyTime: (key, shift, current) => (key === "ArrowRight" ? current + (shift ? 5 : 1) : null),
    onToggle: () => calls.push("toggle"),
    onSpeed: () => calls.push("speed"),
    onSeek: (s) => calls.push("seek " + s),
    onReanalyze: () => calls.push("reanalyze"),
    onMore: (opener) => calls.push("more " + opener.getAttribute("aria-label")),
    ids: true,
  });
  doc.body.appendChild(ui.root);
  return ui;
}

function playerState(root) {
  const q = (selector) => root.querySelector(selector);
  return {
    playLabel: q("#play-btn").getAttribute("aria-label"),
    playDisabled: q("#play-btn").disabled,
    speedDisabled: q("#speed-btn").disabled,
    reanalyzeDisabled: q("#reanalyze-btn").disabled,
    now: q(".va-player__now").textContent,
    total: q(".va-player__total").textContent,
    fill: q(".va-player__fill").style.width,
    valueText: q("#scrub").getAttribute("aria-valuetext"),
    scrubDisabled: q("#scrub").getAttribute("aria-disabled"),
  };
}

const cases = {
  noAudio() {
    const { doc, modules } = fresh();
    const calls = [];
    const ui = mountPlayer(modules, doc, calls);
    ui.setTime(0, 24);
    ui.setReanalyze(false);
    doc.getElementById("play-btn").click();
    doc.getElementById("scrub").dispatchEvent(new doc.defaultView.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    return { ...playerState(ui.root), calls, canReanalyze: ui.canReanalyze() };
  },
  playing() {
    const { doc, modules } = fresh();
    const calls = [];
    const ui = mountPlayer(modules, doc, calls);
    ui.setRecording({ name: "Harbour reading", caption: "15 Oct, 0:24" });
    ui.setAudio(true);
    ui.setReanalyze(true);
    ui.setTime(8.4, 24);
    doc.getElementById("play-btn").click();
    ui.setPlaying(true);
    ui.setSpeed(1.5);
    doc.getElementById("speed-btn").click();
    doc.getElementById("scrub").dispatchEvent(new doc.defaultView.KeyboardEvent("keydown", { key: "ArrowRight", shiftKey: true, bubbles: true }));
    doc.getElementById("reanalyze-btn").click();
    ui.root.querySelector(".va-player__actions .va-btn--icon").click();
    return {
      ...playerState(ui.root),
      calls,
      speed: doc.getElementById("speed-btn").textContent,
      title: doc.getElementById("transport-title").textContent,
      caption: ui.root.querySelector(".va-player__caption").textContent,
    };
  },
  transportOnly() {
    // Compare's transport: no reading to re-analyze, and no page ids that would clash with the
    // reading's player.
    const { doc, modules } = fresh();
    const calls = [];
    const ui = modules.player({
      clock: (s) => Math.floor(s / 60) + ":" + String(Math.round(s) % 60).padStart(2, "0"),
      keyTime: () => null,
      onToggle: () => calls.push("toggle"),
      onSpeed: () => calls.push("speed"),
      onSeek: (s) => calls.push("seek " + s),
    });
    doc.body.appendChild(ui.root);
    ui.setAudio(true);
    ui.root.querySelector(".va-player__play, [aria-label='Play']").click();
    return {
      calls,
      ids: [...ui.root.querySelectorAll("[id]")].map((n) => n.id),
      buttons: [...ui.root.querySelectorAll("button")].map((b) => b.getAttribute("aria-label") || b.textContent),
      title: ui.root.querySelector(".va-player__title")?.textContent ?? null,
    };
  },
  zoomFromSetting() {
    const { doc, modules } = fresh();
    modules.prefs.get = () => ({ display: { default_timeline_zoom: "full" } });
    const zooms = [];
    const host = doc.createElement("div");
    doc.body.appendChild(host);
    modules.renderTimelineHead(host, (zoom) => zooms.push(zoom));
    const pressed = () => [...host.querySelectorAll(".va-seg__btn")]
      .filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent);
    const opened = pressed();
    [...host.querySelectorAll(".va-seg__btn")].find((b) => b.textContent === "Phrase").click();
    return { zooms, opened, afterPress: pressed(), title: host.querySelector("h2").textContent };
  },
  zoomWithoutSetting() {
    const { doc, modules } = fresh();
    modules.prefs.get = () => null;
    const zooms = [];
    const host = doc.createElement("div");
    modules.renderTimelineHead(host, (zoom) => zooms.push(zoom));
    return { zooms };
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = run();
process.stdout.write(JSON.stringify(out));
