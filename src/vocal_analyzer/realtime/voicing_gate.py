"""Adaptive voicing gate: the level a live frame must clear to read as voiced."""

from __future__ import annotations

from collections import deque

from vocal_analyzer.realtime.models import RealtimeConfig

# Adaptive voicing gate (commit 82be8b9, "adaptive noise floor — voicing needs
# headroom over the room"). The absolute floor (RealtimeConfig.min_level_dbfs)
# cannot know any one room: a filtered room at -46 dBFS sails over a -50 gate
# and its rumble reads as an ~88 Hz "voice" for a whole session. So track the
# quietest packet RMS the gate has taken as room and require voicing to clear
# it by a margin — speech rides well above its own room (soft speech ~12-15 dB,
# conversation 20+), while steady noise by definition cannot out-climb itself.
# The four constants below are empirically tuned from that adaptive-gate work.
#
# Which packets count as room (#1398):
# - A packet feeds the room history only when it reads unvoiced. A held note is
#   as steady as a fan: when every packet fed the history, a note quieter than
#   -30 dBFS held past the window became its own floor and gated itself.
# - Take-start seed: every packet that ends within the first PITCH_WINDOW_S of
#   the take feeds the history whatever its voicing, so a room present from
#   the first sample sets the floor without relying on the opening packets'
#   pitch confidence.
# Accepted limits of this rule:
# - A take that begins already on a note quieter than -30 dBFS reads as room
#   until the person pauses: the seed learns the note as the floor.
# - A room that gets louder partway through a take while it reads voiced is
#   not gated, because voiced packets never reach the history.
# Tests: tests/test_realtime/test_noise_floor_gate.py
# (test_quiet_note_held_past_the_floor_window_stays_voiced,
# test_phrases_separated_by_breaths_stay_voiced,
# test_take_start_seed_gates_a_room_the_estimator_calls_confident) and the
# per-constant tests named below, in tests/test_realtime/test_analyzer.py.
#
# The history holds the room packets of the last 10 s of room, so a voiced run
# of any length leaves the room packets before it in place: long enough to
# hold a genuine quiet frame between phrases, short enough to follow a
# changing room while it reads unvoiced. The 10 s length itself is not pinned
# by any test.
NOISE_FLOOR_WINDOW_S = 10.0
# 10 dB of required headroom over the tracked room floor: below the soft-speech
# margin (~12-15 dB) so real speech still passes, above steady noise's own
# self-margin (~0 dB) so it stays gated. Pinned by
# test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor.
NOISE_FLOOR_MARGIN_DB = 10.0
# The adaptive gate never rises above this, so continuous loud input (no
# quiet frame left in the window) cannot gate itself. Pinned by
# test_streaming_analyzer_loud_continuous_input_never_gates_itself.
ADAPTIVE_GATE_CEILING_DBFS = -30.0
# Frames below this RMS are digital silence (mic warm-up zeros), not room
# tone; letting them anchor the floor would disable the gate for a window.
# Pinned by test_streaming_analyzer_warmup_silence_cannot_anchor_the_noise_floor.
NOISE_FLOOR_MIN_RMS = 1e-5


class VoicingGate:
    """The voicing level gate for one live take, as linear RMS.

    Steady room noise (fans, HVAC) is periodic enough to pass the
    autocorrelation confidence gate, so the pitch and resonance estimators also
    require at least ``min_voiced_rms()`` before a frame may read as voiced.
    """

    def __init__(self, config: RealtimeConfig, *, seed_duration_s: float) -> None:
        self._absolute_min_rms: float = max(1e-4, 10.0 ** (config.min_level_dbfs / 20.0))
        # RMS of recent room packets backing the adaptive gate.
        self._room_rms: deque[float] = deque(
            maxlen=max(1, round(NOISE_FLOOR_WINDOW_S / config.packet_duration_s))
        )
        self._seed_samples = round(seed_duration_s * config.sample_rate_hz)

    def observe(self, rms: float, *, voiced: bool, end_sample: int) -> None:
        """Record one packet once its voicing is decided.

        It joins the room history when it read unvoiced or ends inside the
        take-start seed, unless it is digital silence.
        """
        is_room = not voiced or end_sample <= self._seed_samples
        if is_room and rms > NOISE_FLOOR_MIN_RMS:
            self._room_rms.append(rms)

    def min_voiced_rms(self) -> float:
        """The linear RMS a frame must clear to read as voiced.

        The configured absolute floor, or the rolling room floor plus the
        headroom margin, whichever is higher (capped so loud continuous input
        never gates itself).
        """
        if not self._room_rms:
            return self._absolute_min_rms
        margin: float = 10.0 ** (NOISE_FLOOR_MARGIN_DB / 20.0)
        ceiling: float = 10.0 ** (ADAPTIVE_GATE_CEILING_DBFS / 20.0)
        adaptive = min(min(self._room_rms) * margin, ceiling)
        # The ceiling bounds only the adaptive term: a configured absolute
        # floor above -30 dBFS still wins, by explicit user choice.
        return max(self._absolute_min_rms, adaptive)
