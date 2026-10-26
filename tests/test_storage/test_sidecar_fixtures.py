"""Readers against the real stored shapes (ADR 0003 point 5).

``tests/fixtures/storage/sidecars/`` holds redacted copies of 20 of the owner's 43
job blobs and two jobs the current web writer produced from public fixture audio
(the 18-key shape), written by ``scripts/redact_sidecars.py`` from one folder so
their timestamps share one shift. Groups are named by the result's top-level key
count. The 12 ``json-only`` jobs are all the rows the 2026-05-06 ``migrate`` created
from ``history.json``. Of the 31 stored results, the 8 kept are the fewest that
together contain every JSON path (key, nesting and value type) found in their key
set; the other 23 repeat those paths with other numbers. All 31 stay redacted in
the 2026-10-23 architecture design folder.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import shutil
from pathlib import Path

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.jobs import JobStore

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
    "json-only": 12,
    "keys-10": 1,
    "keys-11": 2,
    "keys-13": 2,
    "keys-14": 3,
    "keys-18": 2,
}

# sha256 of AnalysisResult.from_dict(result["analysis"]).to_dict() as compact
# sorted JSON, for every fixture with a result, computed by the current reader.
# A reader change that alters any of them changes
# what a stored session shows.
ANALYSIS_DIGESTS: dict[str, str] = {
    "d3d05e0e-ad65-4f5a-b907-87f1213f801e": (
        "06e631720b4894e6f175f986e0eed306e285bad9202a4efc0efd5f125ca3437b"
    ),
    "77ae2de8-9f3f-4576-9df8-42953b786b30": (
        "1c34946b82062c8b62d5b684af5932b91bcad6ad5ccf45ad98134c8bfb335f45"
    ),
    "7d87cec3-bfb6-456e-ab44-85dc810ee841": (
        "3a2ca4e4b59404043e0f46e51cbbba04ee4854b88dea322eae06d05c39024f60"
    ),
    "9a3df124": "2e6354e0de1705ca1db347181b3fd549bc1b324c9ae440de0430c4624dd7487d",
    "f6824554": "ad2e1e46c73a8bd1f565edae5a8de800b8c3cf38527c63960e832730cb1abb51",
    "32a96ef4": "6c64ecb57aea75979ca416599f0c23aab77107c2e227489551efd2c83c3771d5",
    "44aeff48": "55b51a6aaecd460bc1ea34bb1c9fe11d6063731b85ed9378adb6c22797e2264e",
    "eac61507": "e0a3e80fa5872e412656712ca03b9c8124211e7461b03a3128ce8239aec5ab38",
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

    assert (summary.jobs_indexed, summary.errors) == (22, ())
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
    assert len(without_result) == 12
