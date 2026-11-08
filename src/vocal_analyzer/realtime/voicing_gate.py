"""Adaptive voicing gate: the level a live frame must clear to read as voiced."""

from __future__ import annotations

from collections import deque

# Adaptive voicing gate (commit 82be8b9, "adaptive noise floor — voicing needs
# headroom over the room"). The absolute floor (RealtimeConfig.min_level_dbfs)
# cannot know any one room: a filtered room at -46 dBFS sails over a -50 gate
# and its rumble reads as an ~88 Hz "voice" for a whole session. So track the
# quietest recent packet RMS and require voicing to clear it by a margin —
# speech rides well above its own room (soft speech ~12-15 dB, conversation
# 20+), while steady noise by definition cannot out-climb itself. The four
# constants below are empirically tuned from that adaptive-gate work; the
# regression tests named per constant live in
# tests/test_realtime/test_analyzer.py.
#
# 10 s of rolling packet RMS: long enough to hold a genuine quiet frame
# between phrases, short enough to follow a changing room. The gate behavior
# is exercised by
# test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor, but
# that test feeds only ~1.5 s of audio — the 10 s window length itself is
# not pinned by any test.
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

    def __init__(self, *, min_level_dbfs: float, packet_duration_s: float) -> None:
        self._absolute_min_rms: float = max(1e-4, 10.0 ** (min_level_dbfs / 20.0))
        # Rolling per-packet RMS history backing the adaptive gate.
        self._room_rms: deque[float] = deque(
            maxlen=max(1, round(NOISE_FLOOR_WINDOW_S / packet_duration_s))
        )

    def observe(self, rms: float) -> None:
        """Add one packet's RMS to the room history, skipping digital silence."""
        if rms > NOISE_FLOOR_MIN_RMS:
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
