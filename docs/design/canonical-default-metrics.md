# Canonical default metrics (cross-surface rule)

Extracted 2026-07 from `prototypes/INTEGRATION-PLAN.md` §4 (the redesign spec, all 10 PRs merged; issue #304 closed 2026-07-12).

The user's redirect: getting **the best evidence-backed default representation** and **consistency
across pages in what's shown by default** matters more than the targets-editing UI. Encoded as a rule,
not a one-off:

> **Each metric family declares a single _canonical default field_ in the registry. Every surface
> renders that field by default. Users may customize away from it per-surface (§3.4), but the default
> is uniform and evidence-anchored.**

**Resonance is the worked example, confirmed against our own docs (`docs/user/en/formants.md`):**
- **Formant dispersion** is the canonical resonance quantity — a *whole-recording, largely
  vowel-independent* resonance proxy (lower = longer tract, higher = shorter). Bands center on the
  2026 scientific audit (feminine onset 1175 Hz; Pisanski & Rendall 2011, Reby & McComb 2003).
- **VTL (cm)** is *derived from* dispersion (Reby & McComb 2003 regression) and "moves monotonically
  with dispersion, so the two tiles will never disagree" — it's the **same information in cm**, kept
  as an optional display unit, **not** a competing default.
- **F1/F2/F3 medians** are dispersion's inputs → demote to detail.
- Honest caveat to carry into the UI copy: dispersion bands are "continuity-oriented heuristics, not
  clinical cutoffs ... weaker direct perceptual validation than speaking F0." (So the resonance
  evidence dot stays *continuity-tested*, while speaking F0 is *externally anchored*.)

Mechanically: the family/canonical-default declaration lives in `metric_registry.py` (1.1), the Home
trend channel (3.4/3.5), the Studio resonance headline + timeline contour (4.3/4.5), and the Practice
resonance readout (5.3) **all read that same canonical field** — consistency is enforced by
construction, not by remembering to match three files.

**Locked decision — resonance is shown as formant dispersion in _hertz_ on every surface; there is no
0–100 "resonance score."** Home, Practice, and Analyze all display the dispersion value in Hz next to
an explicit target band; the at-a-glance "where am I vs. target" signal is carried by the visual
element (Home LED meter / Practice ring band / Analyze spectrum + timeline band), not by a number. We
deliberately do **not** rescale dispersion onto 0–100: resonance is a *target range* (feminine onset
≈ 1175 Hz), not a climb-forever scale, so a 0–100 "score" would imply 100 = best and quietly reward
overshoot — the same honesty trap pitch avoids by also being Hz-with-a-band. VTL (cm) stays an
optional **unit** toggle (Display preference), never a competing default. This retires the old ad-hoc
"brightness 0–100" index, which was itself a source of the original cross-page inconsistency. The
implementing agent must not reintroduce a normalized resonance score.
