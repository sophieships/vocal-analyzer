"""Tests for the shared platform user-data root."""

from vocal_analyzer.cli import migrate_cmd
from vocal_analyzer.storage import enrollments, jobs
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT


def test_durable_stores_share_one_platform_data_root() -> None:
    assert jobs.DEFAULT_ROOT == DEFAULT_DATA_ROOT
    assert migrate_cmd.DEFAULT_DATA_DIR == DEFAULT_DATA_ROOT
    assert enrollments.enrollment_dir().parent == DEFAULT_DATA_ROOT
