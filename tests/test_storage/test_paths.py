"""Tests for the shared platform user-data root."""

from vocal_analyzer.cli import migrate_cmd
from vocal_analyzer.storage import enrollments, job_storage
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT
from vocal_analyzer.web import practice_records


def test_durable_stores_share_one_platform_data_root() -> None:
    assert job_storage.DEFAULT_ROOT == DEFAULT_DATA_ROOT
    assert migrate_cmd.DEFAULT_DATA_DIR == DEFAULT_DATA_ROOT
    assert enrollments.enrollment_dir().parent == DEFAULT_DATA_ROOT
    assert practice_records.get_practice_path().parent == DEFAULT_DATA_ROOT
