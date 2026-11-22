"""The phone-aligner report's Markdown tables."""

from __future__ import annotations

from benchmarks.phone_aligner.report import render


def _edge(median: float | None, *shares: float | None) -> dict[str, object]:
    return {
        "median_abs_ms": median,
        **{f"within_{t}ms": share for t, share in zip((10, 20, 25, 50), shares, strict=True)},
    }


REPORT = {
    "utterances": 40,
    "speakers": 4,
    "audio_s": 300.5,
    "reference_pronunciations": 7,
    "boundaries": {
        "ctc": {
            "exact": {
                "all": {
                    "vowels": 812,
                    "onset": _edge(14.0, 0.4, 0.71, 0.8, 0.955),
                    "offset": _edge(None, None, None, None, None),
                    "missed_share": 0.0123,
                    "merged_share": None,
                    "pronunciation_mismatch_words": 3,
                }
            }
        }
    },
    "spread": {
        "ctc": {
            "stressed": {
                "groups": 12,
                "tokens": 300,
                "f1_sd_pct": 8.5,
                "f2_sd_pct": None,
                "joint_sd_pct": 6.25,
            }
        }
    },
    "resources": {
        "ctc": {
            "peak_rss_bytes": 812_400_000,
            "model_bytes": 95_600_000,
            "load_s": 1.2,
            "median_s_per_audio_s": 0.04,
        },
        "whisper": {
            "peak_rss_bytes": 1_500_000_000,
            "model_bytes": 480_000_000,
            "load_s": 3.0,
            "median_s_per_audio_s": None,
        },
    },
    "failures": {"ctc": {}, "whisper": {"too long": 2, "no words": 1}},
}


def test_the_report_has_one_row_per_candidate_transcript_and_group() -> None:
    lines = render(REPORT).splitlines()

    assert lines[0] == "# Phone aligner measurement (#1236)"
    assert lines[2] == (
        "40 LibriSpeech test-clean utterances, 4 speakers, 300.5 s; 7 word tokens outside "
        "CMUdict took the reference alignment's pronunciation."
    )
    assert (
        "| ctc | exact | all | 812 | 40.0% / 71.0% / 80.0% / 95.5% | 14.0 ms | - / - / - / - "
        "| - ms | 1.2% | - | 3 |"
    ) in lines
    assert "| ctc | stressed | 12 | 300 | 8.5 | - | 6.25 |" in lines


def test_resources_list_each_candidates_failures_and_license() -> None:
    lines = render(REPORT).splitlines()

    assert "| ctc | 812 MB | 96 MB | 1.2 s | 0.04 |  |" in lines
    assert "| whisper | 1500 MB | 480 MB | 3.0 s | - | too long 2, no words 1 |" in lines
    licenses = [
        line for line in lines if line.startswith(("| ctc | harness", "| whisper | faster"))
    ]
    assert len(licenses) == 2
    assert "yes, with the MIT notice" in licenses[1]
