"""Measure the existing native MLX backend on the committed speech fixture."""

import json
import time
from pathlib import Path

from vocal_analyzer.engine.transcription import transcribe_audio

results = {}
for model in ("tiny", "small"):
    start = time.perf_counter()
    transcript = transcribe_audio(Path(__file__).parent / "fixtures/jfk.wav", model, backend="mlx")
    results[model] = {"seconds": time.perf_counter() - start, "result": transcript.to_dict()}
print(json.dumps(results, indent=2))
