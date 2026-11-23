"""Research-local formant suite tests using invented rows and generated audio."""

import csv
import hashlib
import io
import wave
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import parselmouth
import pytest

from benchmarks import archive_cache, transfer
from benchmarks.validation import arctic_egg_derive, hillenbrand, hillenbrand_analysis
from benchmarks.validation.hillenbrand import Acoustics, Identification, Timing, Token
from benchmarks.validation.hillenbrand_analysis import CONFIG, Comparison, f0_bin, score_token
from benchmarks.validation.hillenbrand_report import _f4_flags, _metric, render_report, write_result
from vocal_analyzer.engine.analyzer import analyze_workspace, prepare_analysis_workspace
from vocal_analyzer.engine.formant_analysis import PreparedFormantAnalysis
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.models.timeline import AlignedVowelSegment

COARSE = "w99ei 301 241 431 2111 3111 0 420 2100 3100 430 0 3200 440 2220 3300"
FINE = (
    "w99ey 302 242 432 2112 3112 401 2001 3001 402 2002 3002 403 2003 3003 "
    "404 2004 3004 405 0 3005 406 2006 3006 407 2007 3007 408 2008 3008"
)
TIMING = "w99ei 80 381 172 212"
IDENTIFICATION = "w99ei.w 20 0 1 4 13 2 0 0 0 0 0 0 0 eh *"


def test_parses_every_acoustic_column_with_missingness() -> None:
    coarse = hillenbrand.parse_acoustics(f"Invented header\n\n{COARSE}\n")["w99ey"]
    assert coarse == Acoustics(
        "w99ei",
        301,
        241,
        (431, 2111, 3111, None),
        {20: (420, 2100, 3100), 50: (430, None, 3200), 80: (440, 2220, 3300)},
    )
    fine = hillenbrand.parse_acoustics(FINE, fine=True)["w99ey"]
    assert fine == Acoustics(
        "w99ey",
        302,
        242,
        (432, 2112, 3112),
        {
            10: (401, 2001, 3001),
            20: (402, 2002, 3002),
            30: (403, 2003, 3003),
            40: (404, 2004, 3004),
            50: (405, None, 3005),
            60: (406, 2006, 3006),
            70: (407, 2007, 3007),
            80: (408, 2008, 3008),
        },
    )


def test_parses_all_timing_and_listener_columns() -> None:
    timing = hillenbrand.parse_timing(TIMING)["w99ey"]
    assert timing == Timing("w99ei", 80, 381, 172, 212)
    assert timing.steady_window_s() == pytest.approx((0.172, 0.212))
    assert timing.at_percent_s(20) == pytest.approx(0.1402)
    near_onset = replace(timing, judge_1_ms=76, judge_2_ms=82)
    assert near_onset.steady_window_s() == pytest.approx((0.080, 0.120))
    coincident = replace(timing, judge_1_ms=212)
    assert coincident.steady_window_s() == pytest.approx((0.192, 0.232))

    assert hillenbrand.parse_identifications(IDENTIFICATION)["w99ey"] == Identification(
        "w99ei.w",
        20,
        {
            "iy": 0,
            "ih": 1,
            "ey": 4,
            "eh": 13,
            "ae": 2,
            "ah": 0,
            "aw": 0,
            "oa": 0,
            "oo": 0,
            "uw": 0,
            "uh": 0,
            "er": 0,
        },
        "eh",
        True,
    )
    assert hillenbrand.parse_identifications(IDENTIFICATION[:-4] + "ei")["w99ey"].majority == "ey"


def test_rejects_a_duplicate_after_normalization_and_a_short_row() -> None:
    with pytest.raises(ValueError, match="Duplicate token w99ey"):
        hillenbrand.parse_acoustics(f"{COARSE}\n{COARSE.replace('ei', 'ey', 1)}")
    with pytest.raises(ValueError, match="column count"):
        hillenbrand.parse_acoustics(COARSE.rsplit(maxsplit=1)[0])


def _zip(files: dict[str, str | bytes]) -> bytes:
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return stream.getvalue()


def test_joins_nested_audio_to_annotations_without_extraction(tmp_path: Path) -> None:
    archive = tmp_path / "fixture.zip"
    archive.write_bytes(
        _zip(
            {
                "vowdata.dat": COARSE,
                "bigdata.dat": FINE,
                "timedata.dat": TIMING,
                "iddata.dat": IDENTIFICATION,
                "men.zip": _zip({}),
                "kids.zip": _zip({}),
                "women.zip": _zip(
                    {"nested/W99EY.WAV": b"invented audio bytes", "readme.txt": "ignored"}
                ),
            }
        )
    )
    [row] = hillenbrand.iter_tokens(archive)
    assert (row.token_id, row.group, row.vowel) == ("w99ey", "women", "ey")
    assert row.wav == b"invented audio bytes"
    assert row.timing.judge_2_ms == 212
    assert row.coarse.steady_hz[3] is None
    assert row.fine.contour_hz[80] == (408, 2008, 3008)
    assert row.identification.misidentified
    assert list(tmp_path.iterdir()) == [archive]


def _serve_archive(monkeypatch, tmp_path: Path, body: bytes) -> list[str]:
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(archive_cache, "ensure_layout", lambda: None)
    monkeypatch.setattr(transfer, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(
        hillenbrand,
        "ARCHIVE",
        replace(hillenbrand.ARCHIVE, expected_digest=hashlib.sha256(b"fixture").hexdigest()),
    )
    fetches: list[str] = []

    def serve(request, *, timeout):
        fetches.append(request.full_url)
        return io.BytesIO(body)

    monkeypatch.setattr(transfer.urllib.request, "urlopen", serve)
    return fetches


def test_reuses_verified_cache_and_rejects_tampering(monkeypatch, tmp_path: Path) -> None:
    fetches = _serve_archive(monkeypatch, tmp_path, b"fixture")
    path = hillenbrand.corpus_archive()
    assert path == tmp_path / "hillenbrand.zip"
    assert hillenbrand.corpus_archive() == path
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Digest mismatch"):
        hillenbrand.corpus_archive()
    assert fetches == [hillenbrand.ARCHIVE.url]


def test_corpus_download_stops_at_the_archive_size(monkeypatch, tmp_path: Path) -> None:
    _serve_archive(monkeypatch, tmp_path, b"fixture plus trailing bytes")
    monkeypatch.setattr(hillenbrand, "ARCHIVE_BYTES", 7)
    with pytest.raises(RuntimeError, match="exceeds the 7-byte download limit"):
        hillenbrand.corpus_archive()
    assert list(tmp_path.iterdir()) == []


def test_download_cap_discards_oversized_partial_archive(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        transfer.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"oversized")
    )
    with pytest.raises(RuntimeError, match="exceeds the 3-byte download limit"):
        transfer._attempt_download(hillenbrand.ARCHIVE, tmp_path / "corpus.zip", max_bytes=3)
    assert list(tmp_path.iterdir()) == []


def _synthetic_token() -> tuple[Token, parselmouth.Sound]:
    times = np.arange(19_200) / 16_000
    samples = sum(np.sin(2 * np.pi * 130 * i * times) / i for i in range(1, 21))
    pcm = np.rint(8000 * samples).astype("<i2")
    wav = io.BytesIO()
    with wave.open(wav, "wb") as stream:
        stream.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        stream.writeframes(pcm.tobytes())
    token = Token(
        "w99ey",
        "women",
        "ey",
        wav.getvalue(),
        hillenbrand.parse_acoustics(COARSE)["w99ey"],
        hillenbrand.parse_acoustics(FINE, fine=True)["w99ey"],
        hillenbrand.parse_timing(TIMING)["w99ey"],
        hillenbrand.parse_identifications(IDENTIFICATION)["w99ey"],
    )
    return token, parselmouth.Sound(pcm.astype(float) / 32768.0, 16_000)


def test_reuses_production_saved_and_aligned_formants() -> None:
    token, sound = _synthetic_token()
    start, end = token.timing.steady_window_s()
    workspace = prepare_analysis_workspace(sound, CONFIG)
    production = analyze_workspace(
        workspace,
        CONFIG,
        aligned_vowel_segments=[AlignedVowelSegment(token.vowel, start, end)],
    ).formants
    observed = score_token(token)
    assert observed.ceiling_hz == production.formant_ceiling_hz
    assert observed.comparisons["saved"].estimate_hz == (
        production.f1_median or None,
        production.f2_median or None,
        production.f3_median or None,
        production.f4_median,
    )
    assert production.per_vowel is not None
    [vowel] = production.per_vowel.vowel_segments
    assert observed.comparisons["judge window"].estimate_hz[:3] == (vowel.f1, vowel.f2, vowel.f3)


def test_trajectory_reads_three_distinct_points_on_the_selected_track(monkeypatch) -> None:
    class Track:
        def __init__(self, offset):
            self.offset = offset

        def get_value_at_time(self, index, time):
            return index * 1000 + round(time * 10_000) + self.offset

        def get_bandwidth_at_time(self, index, time):
            return 100

    def prepare(*args, optimize_ceiling=False, **kwargs):
        return PreparedFormantAnalysis(Track(0 if optimize_ceiling else -100), 6500)

    monkeypatch.setattr(hillenbrand_analysis, "prepare_formant_analysis", prepare)
    token, _ = _synthetic_token()
    observed = score_token(token).comparisons
    assert observed["20% point"].estimate_hz == (2402, 3402, 4402)
    assert observed["50% point"].estimate_hz == (3305, 4305, 5305)
    assert observed["80% point"].estimate_hz == (4208, 5208, 6208)


def test_error_denominators_and_f0_boundaries() -> None:
    rows = [
        Comparison((None,), (300,)),
        Comparison((400,), (None,)),
        Comparison((400,), (420,)),
        Comparison((400,), (300,)),
    ]
    assert _metric(rows, 0) == "-40.0 / 60.0 / 72.1 / 25.0% / 33.3% / 50.0%"
    assert [f0_bin(value) for value in (179, 180, 220, 260, 261, None)] == [
        "<180 Hz",
        "180-<220 Hz",
        "220-260 Hz",
        "220-260 Hz",
        ">260 Hz",
        "missing",
    ]


def test_f4_signature_requires_bandwidth_and_matching_f3_and_f5() -> None:
    token, _ = _synthetic_token()
    result = replace(
        score_token(token),
        f5_hz=4150,
        f4_bandwidth_hz=1300,
        comparisons={"saved": Comparison((400, 1800, 3000, 4250), (401, 1798, 2960, 3200))},
    )
    assert _f4_flags(result) == (True, True, True, True, True)
    no_bandwidth = replace(result, f4_bandwidth_hz=None)
    assert _f4_flags(no_bandwidth) == (False, True, True, True, False)
    assert _f4_flags(replace(result, f5_hz=4700)) == (True, True, True, False, False)


def test_broad_pole_requires_coincidence_inside_the_judge_window(monkeypatch) -> None:
    f5_matches = {0.18, 0.30}

    class Track:
        def get_value_at_time(self, index, time):
            if index == 5:
                return 4250 if time in f5_matches else 5100
            return (400, 1800, 3000, 3200)[index - 1]

        def get_bandwidth_at_time(self, index, time):
            return 1300 if time in (0.20, 0.30) else 100

    voiced = VoicedFrameInfo(np.array([0.18, 0.20, 0.30]), np.ones(3, dtype=bool), 3)
    monkeypatch.setattr(
        hillenbrand_analysis,
        "extract_pitch",
        lambda *args, **kwargs: (SimpleNamespace(median=130), voiced),
    )
    monkeypatch.setattr(
        hillenbrand_analysis,
        "prepare_formant_analysis",
        lambda *args, **kwargs: PreparedFormantAnalysis(Track(), 6500),
    )
    token, _ = _synthetic_token()
    token = replace(token, coarse=replace(token.coarse, steady_hz=(400, 1800, 3000, 4250)))
    candidate = score_token(token)
    assert _f4_flags(candidate)[-1] is True
    assert candidate.broad_pole_in_window is False

    f5_matches.add(0.20)
    assert score_token(token).broad_pole_in_window is True
    missing_label = replace(token, coarse=replace(token.coarse, steady_hz=(400, 1800, 3000, None)))
    assert score_token(missing_label).broad_pole_in_window is None


def test_report_counts_judge_marks_outside_the_nucleus() -> None:
    token, _ = _synthetic_token()
    timing = replace(token.timing, judge_1_ms=76, judge_2_ms=92)
    assert timing.steady_window_s() == pytest.approx((0.080, 0.120))
    report = render_report([score_token(replace(token, timing=timing))])
    assert "Mean absolute judge difference: 16.00 ms." in report
    assert "Judge marks outside the nucleus: 1." in report


def test_report_compares_ceiling_mae_on_shared_f4_pairs() -> None:
    token, _ = _synthetic_token()
    result = score_token(token)
    rows = []
    for saved, heuristic in ((4350, 4050), (None, 5000), (None, 4800)):
        comparisons = dict(result.comparisons)
        ref = (400, 1800, 3000, 4250)
        comparisons["saved"] = Comparison(ref, (400, 1800, 3000, saved))
        comparisons["saved, heuristic ceiling"] = Comparison(ref, (400, 1800, 3000, heuristic))
        rows.append(replace(result, comparisons=comparisons))
    assert "| women | 3 | 1 | 100.0 | 200.0 | 66.7% | 0.0% |" in render_report(rows)


def test_wav_decoder_reuses_shared_pcm_and_checks_corpus_format(monkeypatch) -> None:
    token, sound = _synthetic_token()
    read_wav = arctic_egg_derive.read_wav
    calls = []

    def decode(payload):
        calls.append(payload)
        return read_wav(payload)

    monkeypatch.setattr(arctic_egg_derive, "read_wav", decode)
    assert np.array_equal(hillenbrand_analysis._read_wav(token).values, sound.values)
    assert calls == [token.wav]

    for channels, rate in ((2, 16000), (1, 8000)):
        decoded = np.zeros((channels, 32)), rate
        monkeypatch.setattr(arctic_egg_derive, "read_wav", lambda _, decoded=decoded: decoded)
        with pytest.raises(ValueError, match="Unexpected WAV format"):
            hillenbrand_analysis._read_wav(token)


def test_written_result_has_the_report_and_one_csv_row_per_token(tmp_path: Path) -> None:
    result = score_token(_synthetic_token()[0])
    ref = (400, 1800, 3000, 4250)
    rows = []
    for estimate, searched in (
        ((410, 1790, 3010, 4300.04), True),
        ((410, 1790, 3010, None), False),
    ):
        comparisons = {**result.comparisons, "saved": Comparison(ref, estimate)}
        rows.append(
            replace(
                result,
                comparisons=comparisons,
                f5_hz=4260.0,
                duration_s=1.25,
                ceiling_search_ran=searched,
                reduced_order_search_ran=False,
                f4_refit_adopted=searched,
            )
        )

    write_result(tmp_path / "out", rows)

    report = (tmp_path / "out" / "report.md").read_text()
    assert "The suite measured 2 /hVd/ tokens (2.50 s)." in report
    assert (
        "a ceiling for 1 tokens, tried reduced order on 0 tokens and took F4 from a\n"
        "four-formant refit on 1 tokens." in report
    )
    with (tmp_path / "out" / "tokens.csv").open(newline="") as handle:
        written = list(csv.DictReader(handle))
    assert [row["token"] for row in written] == ["w99ey", "w99ey"]
    assert [row["saved_f4_error_hz"] for row in written] == ["50.0", ""]
    assert [(row["f4_hz"], row["f5_hz"]) for row in written] == [
        ("4300.04", "4260.0"),
        ("", "4260.0"),
    ]
    assert [row["f5_matches"] for row in written] == ["True", "True"]
    assert written[0]["group"] == "women"
    assert [row["ceiling_search_ran"] for row in written] == ["True", "False"]
    assert [row["f4_refit_adopted"] for row in written] == ["True", "False"]
