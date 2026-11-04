"""DOM render tests for the Practice surface's post-Stop recap.

Each scenario under ``tests/fixtures/web/surfaces`` seeds the boot-time fetch bodies and
a finished take; ``tests/web_golden/surface_render.mjs`` drives practice.ts finishSession and
serializes ``#practice-view``. The tests assert the branch each scenario forces: the recap
headline and per-metric stats, the notice in place of the recap for a take that heard no voice,
the comparison line and the guided-session controls.
Live-mic streaming is out of scope; only the post-stop DOM is driven.
"""

from __future__ import annotations

import re

import pytest

from tests.test_web.surface_harness import scenario_dom

pytestmark = pytest.mark.xdist_group(name="surface_dom")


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


def _stat(dom: str, label: str) -> tuple[str, str] | None:
    """Return the (value, caption) of the recap's Stat cell named ``label``."""
    match = re.search(
        rf'<p class="va-stat__label">{re.escape(label)}</p>\s*'
        r'<p class="va-stat__value va-num">([^<]*)</p>\s*<p class="va-stat__caption">([^<]*)</p>',
        dom,
    )
    return (match.group(1), match.group(2)) if match else None


def _delta(dom: str) -> tuple[str, str] | None:
    """Return the (kind, text) of the recap's one comparison under the Standing."""
    match = re.search(
        r'<div class="va-recap__deltas">\s*<p class="va-delta va-delta--(\w+)">\s*'
        r'(?:<span aria-hidden="true" class="va-delta__glyph"></span>\s*)?'
        r"<span>([^<]*)</span>\s*</p>\s*</div>",
        dom,
    )
    return (match.group(1), match.group(2)) if match else None


# The Resonance cell's value until the saved analysis measures it: three en dashes and the unit.
RESONANCE_PLACEHOLDER = "\u2013 \u2013 \u2013 Hz"


# ── Practice: finishSession post-Stop summary ──────────────────────────────


def test_practice_summary_renders_recap_for_voiced_take(
    rendered_scenarios: dict[str, str],
) -> None:
    """finishSession renders the recap header, Standing, Stat cells, Pitch through
    the take and a visible Save.

    The seeded take has 8 pitch samples, 7 inside the 165-255 band, and 42 of
    its 60 voiced seconds inside it: 70 % would be the seconds, but the share
    counts samples, 7 / 8 -> 88 %, with the 60 voiced seconds as its caption.
    The median of {160,170,175,180,185,190,195,200} is (180+185)/2 = 182.5 ->
    "183 Hz". The take ran 65 s -> "Sustained ah take, 1:05". Resonance waits
    for the saved analysis. The one sample outside the band, 160 Hz, is under
    it. Skip to the numbers shows them.
    """
    dom = scenario_dom(rendered_scenarios, "practice_summary.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert '<p class="va-recap__take">Sustained ah take, 1:05</p>' in dom
    assert re.search(
        r'<span class="bs-label">Pitch</span>\s*<span class="bs-value">183 Hz</span>\s*'
        r'<span class="va-status-pill" data-status="in">inside your band</span>',
        dom,
    )
    assert '<p class="va-caption">This exercise\'s target, about 165\u2013255 Hz</p>' in dom
    assert _stat(dom, "Time in your band") == ("88 %", "of 1:00 voiced time")
    assert _stat(dom, "Resonance") == (RESONANCE_PLACEHOLDER, "Measured when you save and analyze.")
    assert _stat(dom, "Voiced time") is None
    assert re.search(
        r'<h2 class="va-section">Pitch through the take</h2>\s*'
        r'<p class="va-caption">Inside your band for most of the take, under it now and then\.</p>',
        dom,
    )
    # Save is shown for a voiced take; isolate the Save button markup so a
    # display:none on it (the empty-take branch) would fail this assertion.
    save = _save_button(dom)
    assert "display: none" not in save, "Save button hidden for a voiced take"
    assert "Discard" in dom, "Discard action missing from the recap"


def test_a_take_that_heard_no_voice_ends_in_a_notice_not_a_recap(
    rendered_scenarios: dict[str, str],
) -> None:
    """finishSession discards a take with no voiced samples: the recap stays
    hidden, a warning notice says no voice was heard, and the transport reads
    Try again."""
    dom = scenario_dom(rendered_scenarios, "practice_no_voice.json")
    assert re.search(r'<section[^>]*data-block="summary"[^>]*style="display: ?none', dom), (
        "the recap shows for a take that heard no voice"
    )
    assert re.search(
        r'<section class="va-notice va-notice--warning"[^>]*>.*?'
        r'<p class="va-notice__title">No voice was heard in this take</p>',
        dom,
        re.S,
    ), "no-voice notice missing"
    back = r'<button class="va-btn va-btn--quiet[^"]*"[^>]*>\s*(<[^>]*>\s*)*Back to exercises'
    assert re.search(back, dom)
    assert '<span class="va-transport__label">Try again</span>' in dom


def test_practice_summary_scores_no_resonance_against_the_offline_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """A pitch exercise's take with a targeted resonance band and live
    dispersion samples inside it (median 1225 Hz): the Resonance cell waits for
    the saved analysis and no resonance Standing is drawn, while the pitch
    numbers still render."""
    dom = scenario_dom(rendered_scenarios, "practice_summary_resonance.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert _stat(dom, "Resonance") == (RESONANCE_PLACEHOLDER, "Measured when you save and analyze.")
    assert 'data-metric="resonance" data-size="standing"' not in dom, (
        "the recap placed live resonance on a band"
    )
    assert '<span class="bs-label">Pitch</span>' in dom
    assert _stat(dom, "Time in your band") == ("88 %", "of 0:35 voiced time")


def test_practice_blind_feedback_hides_gauges_but_stats_accumulate(
    rendered_scenarios: dict[str, str],
) -> None:
    """Blind feedback mode hides the live gauges and reveals the ear-first card.

    The scenario seeds surface_display.practice.feedback_mode = "blind" and
    drives five voiced, in-band packets through the live handlePacket path
    (no finishSession). The practice main carries data-fb="blind" (CSS hides
    the gauge zone, shows the blind card), and the transport shows the time
    but no time inside the band.
    """
    dom = scenario_dom(rendered_scenarios, "practice_blind_feedback.json")
    # The fade attribute drives the CSS that hides the gauges / shows the card.
    assert 'data-fb="blind"' in dom, "blind feedback mode did not set data-fb"
    assert 'class="va-blind"' in dom, "the ear-first blind card is not in the DOM"
    assert "Just you and your ear." in dom, "blind card copy missing"
    lead = '<p class="va-blind__lead">Listen to yourself without the numbers.'
    assert lead + " Easy and unhurried is enough.</p>" in dom, "blind card lead missing"
    assert '<span class="va-transport__band" hidden="">' in dom, "Blind showed time inside the band"
    # Take settings, opened from the transport, renders the three modes.
    for label in ("Guide", "Glance", "Blind"):
        assert f">{label}<" in dom, f"feedback control missing the {label} option"


def test_practice_ambiguous_pitch_is_absent_from_recap_scoring(
    rendered_scenarios: dict[str, str],
) -> None:
    """A prior-held reading keeps the live gauge voiced but never enters the
    recap's median or in-band percentage. Of the four 1 s frames the voicing
    gate drops the first, so the take has 0:03 of voiced time."""
    dom = scenario_dom(rendered_scenarios, "practice_pitch_ambiguity.json")

    assert _stat(dom, "Time in your band") == ("50 %", "of 0:03 voiced time")
    assert re.search(
        r'<span class="bs-label">Pitch</span>\s*<span class="bs-value">240 Hz</span>',
        dom,
    ), "ambiguous pitch leaked into the saved-summary median"
    assert ">67 %<" not in dom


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
    # (M9) must still paint: the transport's input level shows the last
    # packet's -18 dBFS, 22 dB above its -40 dBFS floor of a 40 dB span: 55 %.
    assert 'class="va-transport__fill" style="width: 55%;"' in dom, (
        "the coalesced renderLive did not paint the input level"
    )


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
    assert _stat(dom, "Time in your band") is None, "a band-less take must not carry an in-band %"
    assert ">Not targeted<" in dom, "the aside must carry the frozen band-less story"
    assert "Couldn't load" not in dom, "the aside leaked the post-take load failure"


def test_practice_guided_session_enters_from_the_entry_button(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server session_plan renders the "Today's session is ready" entry button under the
    exercise picker; the scenario clicks it, which shows the session header above the picker:
    a Stepper of the four stages with the warmup current, and one button that opens the session
    sheet. The picker captions the stage and the sidebar carries the plan narrative. Entering
    also arms the active stage's exercise.
    """
    dom = scenario_dom(rendered_scenarios, "practice_guided_ladder.json")
    assert 'data-block="session_plan"' in dom, "session block missing"
    states = re.findall(r'class="va-stepper__step" data-state="(\w+)"', dom)
    assert states == ["current", "upcoming", "upcoming", "upcoming"]
    assert '<span class="va-stepper__label">Warmup, straw hum</span>' in dom
    assert '<button aria-haspopup="dialog" class="va-session-header__open" type="button">' in dom
    assert '<span class="va-session-header__title">Today\'s session</span>' in dom
    assert '<span class="va-session-header__caption">0 of 4 done</span>' in dom
    assert '<p class="va-caption">Warmup, 2 min</p>' in dom, "the stage's kind and length missing"
    assert '<h2 class="va-exercise-picker__title">Warmup, straw hum</h2>' in dom, "stage not armed"
    assert "Bright &amp; steady — resonance" in dom, "plan title missing"
    assert "leans brighter" in dom, "plan rationale missing"


def test_practice_carryover_stage_forces_blind_over_saved_guide(
    rendered_scenarios: dict[str, str],
) -> None:
    """A carryover stage is ear-first by design: with the saved feedback mode
    explicitly "guide", arming the carryover rung must still force
    data-fb="blind" (gauges hidden, blind card shown) and lock the segmented
    control in Take settings (disabled buttons) so the fade cannot be toggled
    back mid-stage."""
    dom = scenario_dom(rendered_scenarios, "practice_carryover_blind.json")
    assert 'data-fb="blind"' in dom, "carryover stage did not force blind"
    assert re.search(
        r'<span class="va-chip va-chip--neutral" role="note">\s*<svg[^>]*data-icon="lock"'
        r".*?<span>Blind for this stage</span>",
        dom,
        re.S,
    ), "the locked Blind chip is missing"
    assert "Just you and your ear." in dom, "blind card missing on the carryover stage"
    # Take settings' control is locked: every mode button disabled with the ear-first hint.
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
    """With a genuinely empty practice log the pitch comparison says this is the
    first take with the band (nothing to compare against)."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_first_take.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    assert _delta(dom) == ("plain", "Your first take with this band.")
    # No held take in this scenario, so the listen-back player stays hidden.
    assert "/jobs/" not in dom, "no audio URL should render without a held take"


def test_practice_recap_with_only_context_less_history_is_the_first_with_its_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """Records saved before take contexts existed are never comparable and carry
    no median pitch, so this is the first take the band can compare against."""
    dom = scenario_dom(rendered_scenarios, "practice_recap_history_without_context.json")
    assert _delta(dom) == ("plain", "Your first take with this band.")


def test_narrow_moving_contour_reads_its_reason_instead_of_a_percentage(
    rendered_scenarios: dict[str, str],
) -> None:
    """A Pitch Stair at 168/180/192 Hz with a 16 Hz tolerance is served as
    unscored-narrow-span; a flat 180 Hz voice streams frames with an observed
    value and the reason but no verdict. Nothing is tallied, so the live
    strip and the recap show "steps too close to score" and no On the contour
    percentage (the scenario's expectedSummary pins adherence null)."""
    dom = scenario_dom(rendered_scenarios, "practice_narrow_contour.json")
    assert _stat(dom, "On the contour") == ("—", "steps too close to score"), (
        "recap did not show the narrow-contour reason in the On the contour cell"
    )
    assert "on contour" not in dom
