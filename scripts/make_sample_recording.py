"""Write web/app/sample/reading.json, the reading of the sample recording web/app/sample/sample.wav.

The reading is what the installed app stores and serves for a recording: Whisper's words, one
pipeline run, and the report presented against the feminine reference, the sample profile of
docs/design/redesign/DESIGN-VOICE.md. The app shows it as it is, with no analyzer.

usage: make sample-recording, or uv run python scripts/make_sample_recording.py [--corpus <dir>]
  --corpus <dir> first rebuilds sample.wav from arctic_a0001.wav, arctic_a0002.wav and
  arctic_a0003.wav of CMU ARCTIC speaker slt, joined end to end, from
  http://festvox.org/cmu_arctic/cmu_arctic/cmu_us_slt_arctic/wav/
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import parselmouth

from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.transcription import DEFAULT_MODEL, transcribe_audio
from vocal_analyzer.models.profiles import (
    profile_for,
    resolve_goal_profile,
)
from vocal_analyzer.pipeline import (
    PipelineCapabilities,
    analysis_settings_payload,
    resolve_analysis_config,
    run_analysis_pipeline,
)
from vocal_analyzer.summaries.presentation import present_report, presented_profile

SAMPLE = Path(__file__).resolve().parent.parent / "web" / "app" / "sample"
UTTERANCES = ("a0001", "a0002", "a0003")
PROFILE = "feminine_reference"


def join_corpus(corpus: Path, out: Path) -> None:
    sounds = [parselmouth.Sound(str(corpus / f"arctic_{uid}.wav")) for uid in UTTERANCES]
    parselmouth.Sound.concatenate(sounds).save(str(out), "WAV")


def reading(audio: Path) -> dict:
    config = resolve_analysis_config({}, default_goal_profile=PROFILE)
    profile = resolve_goal_profile(profile_for(PROFILE), {}, show_classification=True)
    transcript = transcribe_audio(audio, DEFAULT_MODEL, language="en")
    output = run_analysis_pipeline(
        load_audio(audio),
        config=config,
        profile=profile,
        show_classification=True,
        analysis_settings=analysis_settings_payload(config, model=DEFAULT_MODEL, backend="auto"),
        capabilities=PipelineCapabilities(),
        transcript=transcript,
        transcript_status={"state": "available", "model": DEFAULT_MODEL},
    )
    report = present_report(output.report, profile=profile, show_classification=True)
    return {**report, "presented_profile": presented_profile(profile)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path)
    args = parser.parse_args()
    audio = SAMPLE / "sample.wav"
    if args.corpus:
        join_corpus(args.corpus, audio)
    text = json.dumps(reading(audio), allow_nan=False, sort_keys=True, separators=(",", ":"))
    (SAMPLE / "reading.json").write_text(text + "\n")


if __name__ == "__main__":
    main()
