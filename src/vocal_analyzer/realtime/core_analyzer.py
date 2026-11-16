"""The live analyzer the server runs: the Rust core's ``StreamingAnalyzer`` through its binding.

It takes and returns what ``vocal_analyzer.realtime.analyzer.StreamingAnalyzer`` does, so
``RealtimeSession`` can run either; the replay comparison in ``tests/test_rust_core`` holds
their packets equal (docs/adr/0012-rust-estimator-core.md). The same single-owner threading
contract applies: one thread calls ``accept_samples`` over the life of an instance.
"""

from __future__ import annotations

import json
from typing import Protocol

import numpy as np
import vocal_analyzer_core

from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket


class PacketAnalyzer(Protocol):
    """What a session needs from a live analyzer, as ``CoreStreamingAnalyzer`` provides it."""

    def accept_samples(
        self, samples: np.ndarray, *, sample_rate_hz: int, timestamp_s: float
    ) -> list[RealtimePacket]: ...


class CoreStreamingAnalyzer:
    def __init__(self, config: RealtimeConfig) -> None:
        self.config = config
        self._core = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config.to_dict()))

    def accept_samples(
        self,
        samples: np.ndarray,
        *,
        sample_rate_hz: int,
        timestamp_s: float,
    ) -> list[RealtimePacket]:
        """Accept one source chunk and return packets for crossed frame boundaries."""
        packets = self._core.accept_samples(
            samples, sample_rate_hz=sample_rate_hz, timestamp_s=timestamp_s
        )
        return [RealtimePacket.from_dict(packet) for packet in json.loads(packets)]
