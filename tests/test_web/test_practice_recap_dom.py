"""DOM render tests for the Practice surface's post-Stop recap.

Each scenario under ``tests/fixtures/web/home_practice`` seeds the boot-time fetch bodies and
a finished take; ``tests/web_golden/home_render.mjs`` drives practice.ts finishSession and
serializes ``#practice-view``. The tests assert the branch each scenario forces: the recap
headline and per-metric stats, the sampleCount-gated Save button (shown for a voiced take,
hidden for an empty or aborted take), the comparison line and the guided-session controls.
Live-mic streaming is out of scope; only the post-stop DOM is driven.
"""

from __future__ import annotations

import re

import pytest

from tests.test_web.home_practice_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")


def _save_button(dom: str) -> str:
    """Return just the 'Save and analyze' button's opening tag.

    Isolating the button keeps the display:none assertions pinned to the
    Save control specifically (the gauge panel and other nodes also carry
    display styles), so a regression that flips Save's visibility is caught
    without matching an unrelated hidden node.
    """
    match = re.search(r"<button[^>]*>Save and analyze</button>", dom)
    assert match is not None, "Save and analyze button not found in recap"
    return match.group(0)


# ── Practice: finishSession post-Stop summary ──────────────────────────────


def test_practice_summary_renders_recap_for_voiced_take(
    rendered_scenarios: dict[str, str],
) -> None:
    """finishSession renders the recap headline, stats, and a visible Save.

    The seeded take has 8 pitch samples, 7 inside the 165-255 band -> 88%
    pitch in band; the median of {160,170,175,180,185,190,195,200} is
    (180+185)/2 = 182.5 -> "183 Hz". Over 65 s -> "1:05 practiced"; the
    headline adds the 88% only once the rating is done, so the unrated render
    shows it in the numbers alone.
    sampleCount > 0 so the Save button is visible (not display:none).
    """
    dom = scenario_dom(rendered_scenarios, "practice_summary.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert re.search(r"<p[^>]*>1:05 practiced</p>", dom), "recap headline wrong"
    assert re.search(r"<div[^>]*>88%</div>\s*<div[^>]*>pitch in the target band</div>", dom)
    for label in ("pitch in the target band", "voiced time"):
        assert f">{label}<" in dom, f"missing recap stat: {label}"
    # The medians are band-scales: 182.5 rounds to 183 Hz, inside 165-255. The
    # dispersion median of {1180,1200,1250,1300} = 1225 rounds to the nearest
    # 10 Hz, 1230, and live resonance has no band.
    assert re.search(
        r'<span class="bs-label">Median pitch</span>\s*<span class="bs-value">183 Hz</span>\s*'
        r'<span class="va-status-pill" data-status="in">inside your band</span>',
        dom,
    )
    assert re.search(
        r'<span class="bs-label">Median live resonance</span>\s*'
        r'<span class="bs-value">1230 Hz</span>\s*'
        r'<span class="va-status-pill" data-status="none">'
        r"no band: live resonance is a rougher estimate</span>",
        dom,
    )
    # Save is shown for a voiced take; isolate the Save button markup so a
    # display:none on it (the empty-take branch) would fail this assertion.
    save = _save_button(dom)
    assert "display: none" not in save, "Save button hidden for a voiced take"
    assert "Discard" in dom, "Discard action missing from the recap"


def test_practice_summary_hides_save_for_empty_take(rendered_scenarios: dict[str, str]) -> None:
    """finishSession hides Save when the take has no voiced samples.

    sampleCount === 0 -> the recap still shows, but the Save button is
    display:none so an empty/aborted take cannot enter the practice log.
    Median pitch/dispersion render as the em-dash placeholder.
    """
    dom = scenario_dom(rendered_scenarios, "practice_summary_empty.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert re.search(r"<p[^>]*>0:12 practiced</p>", dom), "empty-take headline wrong"
    assert re.search(r"<div[^>]*>0%</div>\s*<div[^>]*>pitch in the target band</div>", dom)
    save = _save_button(dom)
    assert "display: none" in save, "Save button should be hidden for an empty take"
    # With no samples the median pitch scale reads the em-dash and has no dot or status.
    assert re.search(
        r'<span class="bs-label">Median pitch</span>\s*<span class="bs-value">—</span>\s*</div>',
        dom,
    ), "empty-take median pitch did not render the em-dash placeholder"
    # Discard stays available so the user can clear the empty recap.
    assert "Discard" in dom, "Discard action missing from the empty recap"


def test_practice_summary_scores_no_resonance_against_the_offline_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """A take with a targeted resonance band and live dispersion samples
    inside it: the recap reports the dispersion median (1230 Hz) but no
    resonance score, while the pitch stats still render."""
    dom = scenario_dom(rendered_scenarios, "practice_summary_resonance.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert re.search(
        r'<span class="bs-label">Median live resonance</span>\s*'
        r'<span class="bs-value">1230 Hz</span>',
        dom,
    )
    assert "zone<" not in dom, "the recap scored live resonance against a band"
    assert "resonance in the target band" not in dom, (
        "the recap scored live resonance against a band"
    )
    for label in (">Median pitch<", ">pitch in the target band<", ">voiced time<"):
        assert label in dom, f"missing baseline recap stat: {label}"


def test_practice_blind_feedback_hides_gauges_but_stats_accumulate(
    rendered_scenarios: dict[str, str],
) -> None:
    """Blind feedback mode hides the live gauges and reveals the ear-first card,
    while the session tallies keep accruing from streamed packets.

    The scenario seeds surface_display.practice.feedback_mode = "blind" and
    drives five voiced, in-band packets through the live handlePacket path
    (no finishSession). The practice main carries data-fb="blind" (CSS hides
    the gauge zone, shows the blind card), and the "This session" stat cells
    render accumulated values — proving the fade is display-only.
    """
    dom = scenario_dom(rendered_scenarios, "practice_blind_feedback.json")
    # The fade attribute drives the CSS that hides the gauges / shows the card.
    assert 'data-fb="blind"' in dom, "blind feedback mode did not set data-fb"
    assert "blind-card" in dom, "the ear-first blind card is not in the DOM"
    assert "Just you and your ear." in dom, "blind card copy missing"
    # Stats accumulated despite the gauges being hidden: all five packets were
    # voiced and in band, so pitch-in-band reads 100%.
    assert ">100%<" in dom, "session stats did not accumulate under blind mode"
    # The feedback control itself renders the three modes.
    for label in ("Guide", "Glance", "Blind"):
        assert f">{label}<" in dom, f"feedback control missing the {label} option"


def test_practice_ambiguous_pitch_is_absent_from_recap_scoring(
    rendered_scenarios: dict[str, str],
) -> None:
    """A prior-held reading keeps the live gauge voiced but never enters the
    recap's median or in-band percentage."""
    dom = scenario_dom(rendered_scenarios, "practice_pitch_ambiguity.json")

    assert re.search(r"<div[^>]*>50%</div>\s*<div[^>]*>pitch in the target band</div>", dom)
    assert re.search(
        r'<span class="bs-label">Median pitch</span>\s*<span class="bs-value">240 Hz</span>',
        dom,
    ), "ambiguous pitch leaked into the saved-summary median"
    assert ">67%<" not in dom


def test_practice_live_contour_score_renders_from_packets(
    rendered_scenarios: dict[str, str],
) -> None:
    """A drill exercise's live contour strip renders from streamed
    packet.exercise scores.

    The scenario arms a pitch-glide drill via the session plan, then drives
    three voiced, within-tolerance exercise-frame scores. The contour strip
    (data-block=exercise_contour) shows and its on-contour percentage reads
    100% (all three frames within tolerance).
    """
    dom = scenario_dom(rendered_scenarios, "practice_contour_score.json")
    assert 'data-block="exercise_contour"' in dom, "exercise contour strip missing"
    assert "Pitch Glide contour" in dom, "contour strip did not label its exercise"
    assert "on contour 100%" in dom, "on-contour percentage did not accumulate to 100%"
    # The armed exercise also surfaces its external-focus cue card.
    assert 'data-block="cue"' in dom, "external-focus cue card missing"
    assert "Let the note float up." in dom, "cue copy did not render"


def test_practice_contour_tally_counts_every_packet_in_a_batch(
    rendered_scenarios: dict[str, str],
) -> None:
    """The on-contour tally must count EVERY gate-accepted packet's verdict —
    and ONLY those — even when the packets arrive as one synchronous batch
    that coalesces into a single paint.

    The scenario drives four score frames in one tick (exactly how
    realtime-client fans out a packet_batch). The first voiced frame carries
    a junk octave-doubled miss — the onset garbage the voicing gate refuses —
    so the tally counts the three later verdicts (hit/miss/hit) -> 67%. A
    regression that ingests the gated frame reads 2/4 -> 50%; one that
    tallies in the coalesced paint path (only the latest packet of the
    frame) reads 100% — the M9 undercount.
    """
    dom = scenario_dom(rendered_scenarios, "practice_contour_batch.json")
    assert 'data-block="exercise_contour"' in dom, "exercise contour strip missing"
    assert "on contour 67%" in dom, (
        "the contour tally must count every gate-accepted packet in a "
        "coalesced batch (50% means the gated onset miss was ingested; "
        "100% means only the frame's latest packet was tallied)"
    )
    # A DOM write that moved from per-packet into the coalesced renderLive
    # (M9) must still paint: the aside level readout shows the last packet's
    # rms_dbfs (-18 dBFS in this scenario).
    assert "-18.0 dBFS" in dom, "the coalesced renderLive did not paint the level readout"


def test_practice_bandless_recap_narrates_the_takes_own_provenance(
    rendered_scenarios: dict[str, str],
) -> None:
    """A tracking-only take (explicit target: null) whose targets REFRESH
    fails mid-take: the recap must tell the take's own frozen story — the
    profile targets no band — not the failure that happened after the
    samples were already scored band-less. The headline carries no %, and
    the aside reads 'Not targeted', never 'Couldn't load'."""
    dom = scenario_dom(rendered_scenarios, "practice_bandless_recap_provenance.json")
    assert "No pitch band is targeted" in dom, "band-less recap copy missing"
    assert "couldn't be loaded" not in dom, (
        "the recap blamed a load failure that postdates the take's scoring"
    )
    assert "% pitch in the target band" not in dom, "a band-less take must not carry an in-band %"
    assert ">Not targeted<" in dom, "the aside must carry the frozen band-less story"
    assert "Couldn't load" not in dom, "the aside leaked the post-take load failure"


def test_practice_recap_is_ear_first_with_listen_back_and_gated_numbers(
    rendered_scenarios: dict[str, str],
) -> None:
    """The redesigned recap leads with the ear: a listen-back player for the
    held take, a 1-5 self-rating, and the objective numbers blurred until the
    user shows them with "Show results" or "Skip rating".

    The scenario seeds a held take (heldJobId) and two prior Pitch Glide records
    averaging 70% in band; the take reads 100% in band, so the delta caption
    reports the gain. The numbers block still carries the `blurred` gate class
    and is inert, so assistive technology cannot read it either (unrated in
    the render), proving the ear-first reveal.
    """
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    # Listen-back player for the held take.
    assert "Listen back first" in dom, "listen-back player missing for a held take"
    assert "<audio" in dom, "recap audio element missing"
    assert "/jobs/held-abc123/audio" in dom, "audio not pointed at the held take"
    # Ear-first self-rating with the numbers gated behind the `blurred` class.
    assert "by ear — before the numbers" in dom, "self-rating prompt missing"
    assert dom.count('class="rate-dot"') == 5, "self-rating dots missing"
    assert re.search(r'<div class="recap-numbers blurred[^"]*"[^>]* inert=""', dom), (
        "numbers should stay blurred and inert until rated"
    )
    assert re.search(r"<button[^>]*>Skip rating</button>", dom), "Skip rating button missing"
    show = re.search(r"<button[^>]*>Show results</button>", dom)
    assert show is not None and "disabled" in show.group(0), "Show results enabled before a pick"
    # Delta vs the user's recent average (100% take vs a 70% average = +30).
    assert "Up 30 points from your recent 70% average." in dom, "recap delta caption wrong"


def test_practice_self_rating_is_one_named_radio_group(
    rendered_scenarios: dict[str, str],
) -> None:
    """The five self-rating dots are radios sharing one name inside a fieldset whose
    legend asks the question, so assistive technology reads one single choice, and
    each radio is named "<n> of 5", the end radios with the scale's end words. None is
    checked on a fresh recap."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_earfirst.json")
    fieldset = re.search(r"<fieldset[^>]*>(.*?)</fieldset>", dom, re.S)
    assert fieldset is not None, "self-rating group missing"
    group = fieldset.group(1)
    legend = re.search(r"<legend[^>]*>(.*?)</legend>", group)
    assert legend is not None
    assert legend.group(1) == "How close did that sound to the voice you're building?"
    radios = re.findall(r"<input[^>]*>", group)
    assert len(radios) == 5
    names = ["1 of 5, not yet", "2 of 5", "3 of 5", "4 of 5", "5 of 5, close"]
    for name, radio in zip(names, radios, strict=True):
        assert 'type="radio"' in radio and 'name="self-rating"' in radio
        assert f'aria-label="{name}"' in radio
        assert "checked" not in radio and "disabled" not in radio


def test_practice_guided_session_enters_from_the_transport_pill(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server session_plan renders the 'Today's session' entry pill in the
    transport bar; the scenario clicks it, which swaps the exercise select for
    the compact stepper: stage 1/4 (the warmup) active, four progress pips,
    the plan narrative in the sidebar, and the exit-to-free control. Entering
    also arms the active stage's exercise.
    """
    dom = scenario_dom(rendered_scenarios, "practice_guided_ladder.json")
    assert 'data-block="session_plan"' in dom, "session controls block missing"
    assert "Today's session" in dom, "entry pill label missing"
    # The click entered guided mode: the stepper shows the active stage.
    assert "1/4 · Warmup — straw hum" in dom, "stepper label missing the active stage"
    assert dom.count('class="step-pip step-pip-') == 4, "expected four progress pips"
    assert 'class="step-pip step-pip-active"' in dom, "the first pip should be active"
    assert dom.count('class="step-pip step-pip-upcoming"') == 3, "remaining pips upcoming"
    assert 'aria-label="Previous stage"' in dom and 'aria-label="Next stage"' in dom
    # The plan narrative (title + rationale) lands in the sidebar context.
    assert "Bright &amp; steady" in dom or "Bright & steady" in dom, "plan title missing"
    assert "leans brighter" in dom, "plan rationale missing"
    # The warmup stage's meta rides the stepper.
    assert "warmup · 2 min" in dom, "active stage meta missing"
    # The escape hatch is present.
    assert "exit to free practice" in dom, "exit-to-free control missing"


def test_practice_carryover_stage_forces_blind_over_saved_guide(
    rendered_scenarios: dict[str, str],
) -> None:
    """A carryover stage is ear-first by design: with the saved feedback mode
    explicitly "guide", arming the carryover rung must still force
    data-fb="blind" (gauges hidden, blind card shown) and lock the segmented
    control (disabled buttons) so the fade cannot be toggled back mid-stage."""
    dom = scenario_dom(rendered_scenarios, "practice_carryover_blind.json")
    assert 'data-fb="blind"' in dom, "carryover stage did not force blind"
    assert "Just you and your ear." in dom, "blind card missing on the carryover stage"
    # The control is locked: every mode button disabled with the ear-first hint.
    assert dom.count("This stage is ear-first") >= 3, "feedback control not locked"
    # The selected pill tells the truth: Blind is enacted, so Blind reads
    # pressed — a disabled Guide showing aria-pressed="true" told the user
    # (and their screen reader) the opposite of what the gauges were doing.
    guide_btn = re.search(r"<button[^>]*>Guide</button>", dom)
    blind_btn = re.search(r"<button[^>]*>Blind</button>", dom)
    assert guide_btn and blind_btn, "feedback mode buttons missing"
    assert 'aria-pressed="true"' in blind_btn.group(0), "forced blind must select Blind"
    assert 'aria-pressed="false"' in guide_btn.group(0), "saved Guide must not read pressed"


def test_practice_recap_first_take_copy_when_no_records_exist(
    rendered_scenarios: dict[str, str],
) -> None:
    """With a genuinely empty practice log the recap says this is the first
    take for the exercise (nothing to compare against) — distinct from the
    records-fetch-failure copy, which must never claim "your first"."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_first_take.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    assert "your first for this exercise" in dom, "first-take fallback copy missing"
    # No held take in this scenario, so the listen-back player stays hidden.
    assert "/jobs/" not in dom, "no audio URL should render without a held take"


def test_practice_recap_with_only_context_less_history_starts_the_comparison(
    rendered_scenarios: dict[str, str],
) -> None:
    """Records saved before take contexts existed are never comparable, so the
    recap has nothing to average. The user has history for the exercise, so the
    line says the comparison starts with this take instead of calling it the
    first."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_history_without_context.json")
    assert (
        "No earlier take with the same setup yet — this one starts the comparison." in dom
    ), "context-less history line missing"
    assert "your first for this exercise" not in dom, "a user with history was told it is a first"


def test_narrow_moving_contour_reads_its_reason_instead_of_a_percentage(
    rendered_scenarios: dict[str, str],
) -> None:
    """A Pitch Stair at 168/180/192 Hz with a 16 Hz tolerance is served as
    unscored-narrow-span; a flat 180 Hz voice streams frames with an observed
    value and the reason but no verdict. Nothing is tallied, so the live
    strip and the recap show "steps too close to score" and no adherence
    percentage (the scenario's expectedSummary pins adherence null)."""
    dom = scenario_dom(rendered_scenarios, "practice_narrow_contour.json")
    assert re.search(
        r"<div[^>]*>steps too close to score</div>\s*<div[^>]*>exercise adherence</div>", dom
    ), "recap did not show the narrow-contour reason in the adherence cell"
    assert "on contour" not in dom
    assert not re.search(r"<div[^>]*>\d+%</div>\s*<div[^>]*>exercise adherence</div>", dom)
