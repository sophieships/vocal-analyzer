from __future__ import annotations

import json
from pathlib import Path

import parselmouth

from benchmarks import no_change
from tests.helpers.streaming_audio import vowel_like_harmonic
from vocal_analyzer.engine.analyzer import AnalysisConfig


def _wav(path: Path, f0_hz: float) -> str:
    fixture = vowel_like_harmonic(f0_hz=f0_hz, duration_s=1.0, formants_hz=(550.0, 1650.0, 2750.0))
    parselmouth.Sound(fixture.samples.astype(float), sampling_frequency=16_000).save(
        str(path), "WAV"
    )
    return path.name


def test_cli_writes_a_table_with_the_group_counts(tmp_path: Path, capsys) -> None:
    def group(group_id: str, speaker: str, f0s: tuple[float, ...]) -> dict[str, object]:
        members = [_wav(tmp_path / f"{group_id}-{i}.wav", f0) for i, f0 in enumerate(f0s)]
        return {"group_id": group_id, "speaker_id": speaker, "members": members}

    groups_json = tmp_path / "groups.json"
    groups_json.write_text(
        json.dumps(
            {
                "strata": [
                    {
                        "name": "same_text_same_session",
                        "ordered": True,
                        "groups": [
                            group("a", "A", (150.0, 152.0)),
                            group("b", "B", (220.0, 223.0)),
                        ],
                    },
                    {
                        "name": "different_text_same_session",
                        "groups": [group("c", "C", (180.0, 185.0))],
                    },
                ]
            }
        )
    )
    output = tmp_path / "out" / "no-change.json"

    no_change.main(
        [
            "--groups-json", str(groups_json),
            "--output", str(output),
            "--cache-dir", str(tmp_path / "cache"),
            "--workers", "1",
            "--resamples", "50",
            "--duration-k", "1",
            "--duration-k", "2",
        ]
    )  # fmt: skip

    markdown = output.with_suffix(".md").read_text()
    assert "2 groups, 2 speakers, 4 recordings (0 failed)" in markdown
    assert "| f0 | Hz | 2 | 2 | 4 | 0 |" in markdown
    # k=2 joins both one-second sentences of speaker C into one two-second recording.
    k2 = markdown.split("### duration_k2")[1]
    assert "1 groups, 1 speakers, 1 recordings (0 failed); mean duration 2.00 s" in k2
    assert "| f0 | Hz | 0 | 0 | 0 | 0 |" in k2
    summary = json.loads(output.read_text())["summary"]
    assert summary["same_text_same_session"]["metrics"]["f0"]["mean_signed_difference"] > 0
    assert "### SEM by recording length" in capsys.readouterr().out


def test_cache_key_follows_the_content_of_every_packaged_trained_file(tmp_path: Path) -> None:
    templates = tmp_path / "engine" / "artifacts" / "templates.json"
    model = tmp_path / "perception" / "artifacts" / "model.json"
    for trained in (templates, model):
        trained.parent.mkdir(parents=True)
        trained.write_text('{"weights": [1.0, 2.0]}')
    first = no_change.analysis_method_key(AnalysisConfig(), tmp_path)

    assert no_change.analysis_method_key(AnalysisConfig(), tmp_path) == first

    templates.write_text('{"weights": [1.0, 2.5]}')
    retrained_templates = no_change.analysis_method_key(AnalysisConfig(), tmp_path)
    model.write_text('{"weights": [1.0, 2.5]}')
    retrained_model = no_change.analysis_method_key(AnalysisConfig(), tmp_path)

    assert len({first, retrained_templates, retrained_model}) == 3
    other_config = AnalysisConfig(optimize_formant_ceiling=False)
    assert no_change.analysis_method_key(other_config, tmp_path) != retrained_model
