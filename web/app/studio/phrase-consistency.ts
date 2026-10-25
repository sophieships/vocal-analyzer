import type { AnalysisReport } from '../application/contracts';
import { el } from '../shared/dom-helpers';
import * as P from './phrase-consistency-logic';
var CARD_ID = "phrase-consistency-card";

function existing() { return document.getElementById(CARD_ID); }

export function clear() {
  var node = existing();
  if (node && node.parentNode) node.parentNode.removeChild(node);
}

function pct(fraction: number) { return Math.round(fraction * 100) + "%"; }

// One phrase chip. Phrases inside the target band read azure and calm; a phrase that drifted
// out carries an amber excursion clause naming the word (when known).
function chip(read: P.PhraseRead) {
  var drifted = !!read.dip;
  var children = [
    el("span", { class: "pc-chip-idx", text: "Phrase " + (read.index + 1) }),
    el("span", { class: "pc-chip-pct mono", text: pct(read.pctInBand) + " in the target band" }),
  ];
  var title = "Phrase " + (read.index + 1) + " · " + pct(read.pctInBand) + " of voiced time in your pitch band";
  if (read.dip) {
    var where = read.dip.word ? " at “" + read.dip.word + "”" : "";
    children.push(el("span", { class: "pc-chip-dip", text: "dipped " + read.dip.state + " band" + where }));
    title += " · dipped " + read.dip.state + " the band" + (read.dip.word ? " at " + read.dip.word : "");
  }
  return el("span", {
    class: "pc-chip" + (drifted ? " drifted" : ""),
    attrs: { title: title },
    children: children,
  });
}

// Render (or clear) the chips from an analysis result. Reads the pitch contour
// + target band from the timeline/targets, and the aligned words from the
// timeline's word segments (falling back to the transcript's segments).
export function render(result: AnalysisReport | null) {
  clear();
  if (!result) return;
  var timeline = result.timeline;
  var band = result.targets?.pitch || null;
  var words = (timeline?.word_segments && timeline.word_segments.length)
    ? timeline.word_segments
    : (result.transcript && result.transcript.segments) || [];
  var reads = P.phraseConsistency(timeline?.pitch_contour || [], band, words);
  if (!reads.length) return; // no band, or no voiced phrases -> nothing to show

  var chips = el("div", { class: "pc-chips flex flex-wrap gap-2" });
  reads.forEach(function (read) { chips.appendChild(chip(read)); });

  var haveWords = !!(words && words.length);
  var note = haveWords
    ? "Share of each phrase's voiced time inside your pitch band — amber marks where a phrase drifted out."
    : "Share of each phrase's voiced time inside your pitch band. Add a transcript to name where a phrase drifted.";

  var card = el("section", {
    class: "reveal rule pt-6 pb-4",
    attrs: { id: CARD_ID, "data-block": "phrase_consistency", "aria-label": "Phrase consistency" },
    children: [
      el("p", { class: "kicker mb-3", text: "Phrase consistency" }),
      chips,
      el("p", { class: "text-[.62rem] text-fog2 mt-3", text: note }),
    ],
  });

  var transcriptCard = document.getElementById("transcript-card");
  if (transcriptCard && transcriptCard.parentNode) {
    transcriptCard.parentNode.insertBefore(card, transcriptCard);
  } else {
    var main = document.getElementById("dashboard-main");
    if (main) main.appendChild(card);
  }
}

