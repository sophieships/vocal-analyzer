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
# sorted JSON, for every fixture with a result, computed by the reader on main
# when the fixtures were committed. A reader change that alters any of them changes
# what a stored session shows.
ANALYSIS_DIGESTS: dict[str, str] = {
    "d3d05e0e-ad65-4f5a-b907-87f1213f801e": (
        "41d756030eae15e3396427612da6c2f78ad95f755bf76ada29a131082955c92b"
    ),
    "77ae2de8-9f3f-4576-9df8-42953b786b30": (
        "c0f7e3838b68cefa117476b09cc26dbf0775311e4791ebe2516130f4758e245e"
    ),
    "7d87cec3-bfb6-456e-ab44-85dc810ee841": (
        "4684f2a68e277ddfb89c18a4119fcc98cd977bae8989fd6ca5baa6f2f5d61dbb"
    ),
    "9a3df124": "cf0ff71288e24827cbdf4de5acd68188ee3006ad4fcb6115d8f7b18f484d4ff6",
    "f6824554": "948b8df34fda71d0b6d866bf11311e450c4228a1585f0eee86709085cedd65ac",
    "32a96ef4": "79831740a4c8a2c1d14b7eca44a90c0d35c60715f8826c1554b9154c614ffa5a",
    "44aeff48": "bf83981874e2ae2ed515e371bc3765a2d50fcc8b3f5dae0ff1caaad5700e1422",
    "eac61507": "b445b10de1c265f982124ca972510c4a7c3ff33207957eb7b1e31f5c456ed5fb",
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
