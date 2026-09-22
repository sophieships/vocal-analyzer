"""Compare the browser probe with native transcripts through the shared pipeline."""

import argparse
import json
import re
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.pipeline import PipelineCapabilities, run_analysis_pipeline
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("browser_probe", type=Path)
parser.add_argument("native_baseline", type=Path)
args = parser.parse_args()
browser = json.loads(args.browser_probe.read_text())["runs"][0]["result"]
native = json.loads(args.native_baseline.read_text())
candidate = TranscriptResult(
    full_text=browser["text"],
    segments=[
        TranscriptSegment(word["text"], word["start"], word["end"]) for word in browser["words"]
    ],
    model_name="tiny.en-q5_1",
    backend_name="whisper.cpp-1.7.6-token-timestamps-split-on-word-v1",
    vowel_formants=[],
)
transcripts = {"browser_candidate": candidate}
transcripts.update(
    {
        f"native_{name}": TranscriptResult.from_dict(value["result"])
        for name, value in native.items()
    }
)
reports = {}
for name, transcript in transcripts.items():
    output = run_analysis_pipeline(
        parselmouth.Sound(str(Path(__file__).parent / "fixtures/jfk.wav")),
        config=AnalysisConfig(sibilant_method="word_gated"),
        profile=FEMININE_REFERENCE,
        show_classification=False,
        analysis_settings={},
        capabilities=PipelineCapabilities(),
        transcript=transcript,
    )
    report = output.report
    reports[name] = {
        "sibilants": report["analysis"].get("sibilants"),
        "sibilant_evidence": report["metric_evidence"]["sibilants"],
        "word_formants": report["transcript"]["vowel_formants"],
        "phone_status": report["alignment"]["phone_status"],
    }
comparisons = {}
for name, transcript in list(transcripts.items())[1:]:
    expected = [re.sub(r"\W", "", word.text.lower()) for word in transcript.segments]
    actual = [re.sub(r"\W", "", word.text.lower()) for word in candidate.segments]
    if actual != expected:
        comparisons[name] = {
            "same_words": False,
            "timestamp_comparison": "requires_sequence_alignment",
        }
        continue
    errors = [
        abs(getattr(a, edge) - getattr(b, edge))
        for a, b in zip(candidate.segments, transcript.segments, strict=True)
        for edge in ("start", "end")
    ]
    delta_formants = {}
    for field in ("f1_median", "f2_median", "f3_median"):
        differences = [
            abs(a[field] - b[field])
            for a, b in zip(
                reports["browser_candidate"]["word_formants"],
                reports[name]["word_formants"],
                strict=True,
            )
            if a[field] is not None and b[field] is not None
        ]
        delta_formants[field] = {
            "compared_words": len(differences),
            "median_absolute_hz": float(np.median(differences)),
            "p95_absolute_hz": float(np.quantile(differences, 0.95)),
        }
    comparisons[name] = {
        "same_words": True,
        "matched_words": len(actual),
        "boundary_difference_mean_seconds": float(np.mean(errors)),
        "boundary_difference_p95_seconds": float(np.quantile(errors, 0.95)),
        "boundary_difference_max_seconds": max(errors),
        "word_formants": delta_formants,
    }
print(json.dumps({"comparisons": comparisons, "reports": reports}, indent=2))
