import type { AnalysisReport } from '../application/contracts';
import { bandSideText } from '../band-status';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import * as P from './phrase-consistency-logic';
var CARD_ID = "phrase-consistency-card";

function existing() { return document.getElementById(CARD_ID); }

export function clear() {
  var node = existing();
  if (node && node.parentNode) node.parentNode.removeChild(node);
}

// "Stayed inside your band." or, for the furthest excursion, "Dipped under your band at "still"."
// ("Rose over …" above it), at the time instead without the words. The band words are the shared
// status phrases (band-status.ts).
function note(read: P.PhraseRead) {
  if (!read.dip) return "Stayed " + bandSideText(null) + ".";
  var where = read.dip.word ? '"' + read.dip.word + '"' : clock(read.dip.time);
  return (read.dip.side === "under" ? "Dipped " : "Rose ") + bandSideText(read.dip.side) + " at " + where + ".";
}

// Phrase card: "Phrase 1, 0:00–0:05", "95 % inside", a bar filled to that share, and the note.
function card(read: P.PhraseRead) {
  var pct = Math.round(read.pctInBand * 100);
  var fill = el("span", { class: "va-phrase__fill" });
  fill.style.width = pct + "%";
  return el("li", { class: "va-phrase", children: [
    el("p", { class: "va-phrase__title", text: "Phrase " + (read.index + 1) + ", " + clock(read.start) + "–" + clock(read.end) }),
    el("p", { class: "va-phrase__share", children: [
      el("span", { class: "va-phrase__pct", text: pct + " %" }), el("span", { text: " inside" })] }),
    el("span", { class: "va-phrase__bar", attrs: { "aria-hidden": "true" }, children: [fill] }),
    el("p", { class: "va-phrase__note", text: note(read) }),
  ] });
}

// Render (or clear) the phrase cards from an analysis result, just before the transcript: each
// phrase's share of voiced time inside the pitch band. Reads the pitch contour and band from the
// timeline and targets, and the aligned words from the timeline's word segments (falling back to
// the transcript's segments).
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

  var section = el("section", {
    class: "va-phrases",
    attrs: { id: CARD_ID, "data-block": "phrase_consistency", "aria-label": "Phrases inside your pitch band" },
    children: [el("ul", { class: "va-phrases__list", children: reads.map(card) })],
  });
  var transcriptCard = document.getElementById("transcript-card");
  if (transcriptCard && transcriptCard.parentNode) {
    transcriptCard.parentNode.insertBefore(section, transcriptCard);
  } else {
    var main = document.getElementById("dashboard-main");
    if (main) main.appendChild(section);
  }
}
