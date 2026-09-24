"""Single-worker adapter over the shared realtime analyzer."""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeStatus
from vocal_analyzer.realtime.transport import decode_float32_pcm, status_reasons


class BrowserRealtimeSession:
    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = RealtimeConfig.from_dict(config)
        self.analyzer = StreamingAnalyzer(self.config)

    def accept_pcm(
        self, pcm: bytes | memoryview, *, timestamp_s: float, queue_depth: int = 0,
        dropped_packets: int = 0, dropped_samples: int = 0,
    ) -> list[dict[str, Any]]:
        samples = decode_float32_pcm(pcm, channel_count=self.config.channel_count)
        packets = self.analyzer.accept_samples(
            samples, sample_rate_hz=self.config.sample_rate_hz, timestamp_s=timestamp_s,
        )
        return [
            replace(packet, status=RealtimeStatus(
                analysis_latency_ms=packet.status.analysis_latency_ms,
                queue_depth=queue_depth, dropped_packets=dropped_packets,
                dropped_samples=dropped_samples,
                reasons=status_reasons(packet.status.reasons, queue_depth=queue_depth,
                                       dropped_packets=dropped_packets),
            )).to_dict()
            for packet in packets
        ]

    def accept_pcm_json(self, pcm: bytes | memoryview, meta_json: str) -> str:
        """``accept_pcm`` with its keyword arguments and its packets encoded as JSON.

        The browser worker calls this bound method once per packet.
        """
        return json.dumps(self.accept_pcm(pcm, **json.loads(meta_json)), allow_nan=False)
