/*
 * The "Hear the target" player: a vowel picker and an audio element that play a synthesized sketch
 * of the profile's pitch and resonance bands, hidden while a take runs.
 */
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import type { AudioArtifact } from '../application/operations';
import * as L from '../practice-logic';
import { el } from '../shared/dom-helpers';
import { runtimeConsented, runtimeUsableWithoutAsking } from '../runtime-consent';
import type { PracticeState, PracticeUI } from './types';

// Error codes meaning this install cannot synthesize at all: the server
// without the optional renderer, or a browser runtime without its render wheel.
const SYNTHESIS_MISSING = ["synthesis_unavailable", "CAPABILITY_UNAVAILABLE"];

export interface TargetSketchHost {
  state: PracticeState;
  ui: PracticeUI;
  /** Asks before downloading the analysis runtime; `verb` names the action on the agree button. */
  confirmDownload(verb: string): Promise<unknown>;
}

export function createTargetSketch(host: TargetSketchHost) {
  const { state, ui } = host;
  // "Hear the target" player. `generation` numbers each render request so a
  // reply that lands after a take started, or after a newer request, is dropped.
  const player = {
    available: false,
    vowel: "a" as L.TargetVowel,
    generation: 0,
    pendingKey: null as string | null,
    loadedKey: null as string | null,
    artifact: null as AudioArtifact | null,
    // The key whose render failed; it is not requested again until a vowel is picked.
    failedKey: null as string | null,
    // The key not rendered because the browser build's runtime is neither installed nor agreed
    // to; a vowel press asks before downloading it.
    waitingKey: null as string | null,
    // The server refused to synthesize although /config listed the renderer;
    // the block stays hidden for the life of the page.
    refused: false,
  };

  function build() {
    ui.sketchButtons = {};
    var picker = el("div", { class: "seg mt-2", attrs: { role: "group", "aria-label": "Vowel" } });
    L.TARGET_VOWELS.forEach(function (choice) {
      var btn = el("button", { text: choice.label, attrs: { type: "button", "aria-pressed": "false" },
        on: { click: function () {
          player.vowel = choice.vowel;
          player.failedKey = null;
          player.waitingKey = null;
          if (runtimeConsented()) { render(); return; }
          // The browser build renders with the analysis runtime, so a press asks before
          // downloading it; it does not ask when the runtime is installed.
          host.confirmDownload("hear the target").then(render, function (err: unknown) {
            console.warn("Practice could not check the analysis runtime", err);
          });
        } } });
      ui.sketchButtons[choice.vowel] = btn;
      picker.appendChild(btn);
    });
    ui.sketchAudio = el("audio", { class: "w-full mt-3", attrs: { controls: "", preload: "none" },
      // The player is hidden during a take, but a media key can still start it.
      on: { play: function () { if (takeActive()) ui.sketchAudio.pause(); } } });
    ui.sketchNote = el("p", { class: "text-xs text-fog2 mt-2", text: "" });
    ui.sketchBlock = el("div", { class: "rule mt-5 pt-5", style: "display:none", children: [
      el("div", { class: "set-label", text: "Hear the target" }),
      picker,
      ui.sketchAudio,
      ui.sketchNote,
    ] });
    return ui.sketchBlock;
  }

  function loadCapability() {
    application.getCapabilities().then(function (caps) {
      var synthesis = caps.optional.synthesis;
      player.available = !!(synthesis && synthesis.klattwerk);
      render();
    }, function (err: unknown) {
      console.warn("Practice could not read the synthesis capability", err);
    });
  }

  function takeActive() {
    return state.running || state.starting || state.finishing;
  }

  function release() {
    player.artifact?.release();
    player.artifact = null;
    player.loadedKey = null;
    ui.sketchAudio.removeAttribute("src");
  }

  // Show the block for the profile bands (the server renders those, not an
  // exercise's) and render the sketch when the bands or vowel changed.
  function render() {
    if (!ui.sketchBlock) return;
    var view = L.targetSketchRequest({
      pitchTarget: state.target, resonanceTarget: state.resonanceTarget, vowel: player.vowel,
      synthesisAvailable: player.available && !player.refused, takeActive: takeActive(),
    });
    ui.sketchBlock.style.display = view.reason === "unavailable" || view.reason === "missing_band" ? "none" : "";
    L.TARGET_VOWELS.forEach(function (choice) {
      var btn = ui.sketchButtons[choice.vowel];
      var on = choice.vowel === player.vowel;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.disabled = !view.request;
    });
    ui.sketchAudio.style.display = view.request ? "" : "none";
    ui.sketchNote.textContent = view.reason === "take_active" ? "Stop the take first"
      : player.failedKey ? "Couldn't render the target sound" : "";
    if (!view.request) {
      if (!ui.sketchAudio.paused) ui.sketchAudio.pause();
      player.generation += 1;
      player.pendingKey = null;
      if (view.reason === "missing_band") release();
      return;
    }
    var bands = [state.target!, state.resonanceTarget!];
    var key = [bands[0].low, bands[0].high, bands[1].low, bands[1].high, view.request.vowel].join(",");
    // The browser build renders nothing until the runtime is installed or its download agreed.
    if (key === player.waitingKey && !runtimeConsented()) {
      ui.sketchAudio.style.display = "none";
      return;
    }
    if (key === player.loadedKey || key === player.pendingKey
      || key === player.failedKey) return;
    var generation = ++player.generation;
    player.pendingKey = key;
    player.failedKey = null;
    ui.sketchNote.textContent = "";
    // The loaded audio is for another vowel or older bands; never leave it playable.
    if (!ui.sketchAudio.paused) ui.sketchAudio.pause();
    release();
    var request = view.request;
    runtimeUsableWithoutAsking().then(function (usable) {
      return usable ? application.synthesizeSketch(request) : null;
    }).then(function (sketch) {
      if (generation !== player.generation) {
        sketch?.audio.release();
        return;
      }
      player.pendingKey = null;
      if (!sketch) {
        player.waitingKey = key;
        render();
        return;
      }
      player.artifact = sketch.audio;
      player.loadedKey = key;
      ui.sketchAudio.setAttribute("src", sketch.audio.url);
    }, function (err: unknown) {
      if (generation !== player.generation) return;
      player.pendingKey = null;
      if (err instanceof ApplicationError && SYNTHESIS_MISSING.indexOf(err.code) !== -1) {
        player.refused = true;
      } else {
        console.warn("Practice could not render the target sketch", err);
        player.failedKey = key;
      }
      render();
    });
  }

  return {
    build,
    render,
    /** The runtime may have been installed in Settings since the last visit; check again. */
    recheckCapability() {
      player.waitingKey = null;
      loadCapability();
    },
  };
}
