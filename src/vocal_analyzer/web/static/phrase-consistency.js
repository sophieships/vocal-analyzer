/*
 * Phrase-consistency chips over the Studio transcript.
 *
 * Additive DOM: this module owns a `#phrase-consistency-card` section it
 * inserts just before the transcript card (so the chips read "over the
 * transcript") and removes when there's nothing to show. It never rewrites the
 * transcript, so the single-session golden snapshot is unaffected when a
 * recording carries no pitch contour (the render is a no-op there).
 *
 * The read is per-phrase and framed as information, not failure: each chip
 * names the phrase and the fraction of its voiced time inside the pitch band,
 * and a phrase that drifted out carries the excursion and the word spoken there
 * ("phrase 3 dipped below band at 'going to'"). Accents are azure (in band) /
 * amber (drifted) only — never rust. Degrades gracefully without a transcript:
 * the phrase reads still render, just without word names.
 *
 * DOM is built with createElement/textContent/setAttribute (security hook);
 * the pure phrase splitting + in-band math lives in phrase-logic.js
 * (window.vaPhraseLogic) and is node-tested without a DOM.
 */
(function () {
  "use strict";

  var P = window.vaPhraseLogic;
  var CARD_ID = "phrase-consistency-card";

  function el(tag, opts) {
    var n = document.createElement(tag);
    opts = opts || {};
    if (opts.class) n.className = opts.class;
    if (opts.text != null) n.textContent = String(opts.text);
    if (opts.attrs) Object.keys(opts.attrs).forEach(function (k) { n.setAttribute(k, opts.attrs[k]); });
    (opts.children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function existing() { return document.getElementById(CARD_ID); }

  function clear() {
    var node = existing();
    if (node && node.parentNode) node.parentNode.removeChild(node);
  }

  function pct(fraction) { return Math.round(fraction * 100) + "%"; }

  // One phrase chip. In-band phrases read azure and calm; a phrase that drifted
  // out carries an amber excursion clause naming the word (when known).
  function chip(read) {
    var drifted = !!read.dip;
    var children = [
      el("span", { class: "pc-chip-idx", text: "Phrase " + (read.index + 1) }),
      el("span", { class: "pc-chip-pct mono", text: pct(read.pctInBand) + " in band" }),
    ];
    var title = "Phrase " + (read.index + 1) + " · " + pct(read.pctInBand) + " of voiced time in your pitch band";
    if (drifted) {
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
  function render(result) {
    clear();
    if (!P || !result) return;
    var timeline = result.timeline || {};
    var band = result.targets && result.targets.pitch ? result.targets.pitch : null;
    var words = (timeline.word_segments && timeline.word_segments.length)
      ? timeline.word_segments
      : (result.transcript && result.transcript.segments) || [];
    var reads = P.phraseConsistency(timeline.pitch_contour || [], band, words);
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

  window.VocalAnalyzerPhraseChips = { render: render, clear: clear };
})();
