"""Readers against the real stored shapes (ADR 0003 point 5).

``tests/fixtures/storage/sidecars/`` holds job blobs that the app versions which
wrote each stored shape produced from the public CMU ARCTIC and JFK clips, passed
through ``scripts/redact_sidecars.py``. Groups are named by the result's top-level
key count; the ``json-only`` jobs are rows that ``migrate`` created from
``history.json`` without a stored result. The README in that folder names the
commit and clip behind each group.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import shutil
from pathlib import Path

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.engine.method_versions import method_version
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.summaries.presentation import headline_method_versions

SIDECARS = Path(__file__).parents[1] / "fixtures" / "storage" / "sidecars"

_OLDEST_KEYS = [
    "analysis",
    "metrics",
    "ranges",
    "schema_version",
    "summary",
    "timeline",
    "transcript",
    "transcript_status",
    "vowel_bars_svg",
    "vowel_space_svg",
]
KEY_SETS = {
    "keys-10": _OLDEST_KEYS,
    "keys-11": sorted([*_OLDEST_KEYS, "metric_evidence"]),
    "keys-13": sorted([*_OLDEST_KEYS, "metric_evidence", "alignment", "evidence_status"]),
    "keys-14": sorted(
        [*_OLDEST_KEYS, "metric_evidence", "alignment", "evidence_status", "targets"]
    ),
    "keys-18": sorted(
        [
            *_OLDEST_KEYS,
            "metric_evidence",
            "alignment",
            "evidence_status",
            "targets",
            "analysis_settings",
            "band_edge_tolerances",
            "method_versions",
            "target_directions",
        ]
    ),
}
JOBS_PER_GROUP = {
    "json-only": 2,
    "keys-10": 1,
    "keys-11": 2,
    "keys-13": 2,
    "keys-14": 2,
    "keys-18": 2,
}

# sha256 of AnalysisResult.from_dict(result["analysis"]).to_dict() as compact
# sorted JSON, for every fixture with a result, computed by the current reader.
# A reader change that alters any of them changes
# what a stored session shows.
ANALYSIS_DIGESTS: dict[str, str] = {
    "25179257-75d0-433f-86da-8d921fd45844": (
        "5e1a3fbdbe2971d01eb3c290df1c5ed46b79ac0a6dc567aed548889860f5d880"
    ),
    "4283b194-4924-48b1-ba2b-fb790a875512": (
        "6a4a1ec1c807a109d19a7f8bc0c38ca17afba1f3ba6285d9f268034b75e43d99"
    ),
    "f90e5e8c-25fb-4ff4-8316-c75c30073b57": (
        "15ca574b9437493b97990628dd6b333d51def67fb5b6dd982b46508571b6187a"
    ),
    "01f6b963": "ffa156792e08e16f6c8c37e69aac294d77fea8966b972dc1ee8b3259f81db822",
    "fbdbebb0": "c77bbe8daf7f2d13ba2f9b67419bdc34b9cb096eaf14d88a2fb79dadd06aca3d",
    "078439ca": "91faf3eee97990b429394a0dce2ae700bd7c20f5aa26363f3889a3ead21e16f3",
    "51c0105e": "c69ce64fda261937133399dfe9b9f5e0e369606ba4e7b0c299d2369a2cd039e4",
    "8a772a1d235b487cae0613783df9df34": (
        "1e6df7eaef6a621daca14b4b5d058cd5d7bb2db66ab0ca78429118ab0cd2e483"
    ),
    "c287df74ec9443fb97064d34e2af5d4f": (
        "d17f3f05a70d48716b81df582c255be43b867f043702732ffd38e3f0cb091728"
    ),
}


def _fixture_jobs() -> dict[str, Path]:
    return {path.parent.name: path.parent for path in sorted(SIDECARS.glob("*/*/job.json"))}


def _install(job_dirs: dict[str, Path], root: Path) -> None:
    """Lay the fixtures out as a data folder: ``root/jobs/<id>/job.json`` and ``result.json``."""
    for job_id, source in job_dirs.items():
        target = root / "jobs" / job_id
        target.mkdir(parents=True)
        shutil.copyfile(source / "job.json", target / "job.json")
        compressed = source / "result.json.xz"
        if compressed.exists():
            (target / "result.json").write_bytes(lzma.decompress(compressed.read_bytes()))


def _analysis_digest(result: dict) -> str:
    analysis = AnalysisResult.from_dict(result["analysis"]).to_dict()
    return hashlib.sha256(
        json.dumps(analysis, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def test_each_group_holds_its_jobs_with_one_key_set() -> None:
    groups: dict[str, int] = {}
    for job_dir in _fixture_jobs().values():
        group = job_dir.parent.name
        groups[group] = groups.get(group, 0) + 1
        compressed = job_dir / "result.json.xz"
        if group == "json-only":
            assert not compressed.exists()
        else:
            assert sorted(json.loads(lzma.decompress(compressed.read_bytes()))) == KEY_SETS[group]

    assert groups == JOBS_PER_GROUP


def test_every_stored_result_reads_to_its_pinned_analysis(tmp_path: Path) -> None:
    jobs = _fixture_jobs()
    _install(jobs, tmp_path)
    store = JobStore(tmp_path)

    digests = {}
    for job_id in jobs:
        job = store.read_job_blob(job_id)
        assert job is not None
        if job.result is not None:
            digests[job_id] = _analysis_digest(job.result)

    assert digests == ANALYSIS_DIGESTS


def test_rebuilding_the_index_lists_every_job_and_json_only_rows_have_no_result(
    tmp_path: Path,
) -> None:
    jobs = _fixture_jobs()
    _install(jobs, tmp_path)

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert (summary.jobs_indexed, summary.errors) == (11, ())
    store = JobStore(tmp_path)
    without_result = set()
    for job_id in jobs:
        job = store.get(job_id)
        assert job is not None
        if job.result is None:
            without_result.add(job_id)
    assert without_result == {
        job_id for job_id, job_dir in jobs.items() if job_dir.parent.name == "json-only"
    }
    assert len(without_result) == 2


def test_a_stored_report_keeps_the_method_versions_it_was_analyzed_with(tmp_path: Path) -> None:
    """ADR 0013 gives new analyses new stamps; a stored report is never restamped."""
    job_id = "8a772a1d235b487cae0613783df9df34"
    _install({job_id: _fixture_jobs()[job_id]}, tmp_path)
    migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )
    store = JobStore(tmp_path)

    headlines, _ = store.list_session_headlines()
    job = store.get(job_id)

    assert job is not None and job.result is not None
    analysis = AnalysisResult.from_dict(job.result["analysis"])
    assert [headline_method_versions(item.analysis_method_version) for item in headlines] == [
        {
            "f0": "1",
            "formant_dispersion": "2",
            "resonance_scale": "1",
            "pitch_expressiveness": "1",
        }
    ]
    assert method_version(analysis.analysis_method_version, "formants.f1_median") == "3"
    assert (analysis.formants.ceiling_search_ran, analysis.formants.reduced_order_search_ran) == (
        None,
        None,
    )
