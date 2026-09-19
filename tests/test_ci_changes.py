from scripts.ci_changes import needs_full_suite


def test_docs_only_skips_full_suite() -> None:
    assert not needs_full_suite(["docs/user/en/pitch.md", "docs/user/layout.html"])


def test_runtime_and_tooling_changes_run_full_suite() -> None:
    for path in ("Dockerfile", "compose.yml", "scripts/install_service.sh", "src/app.py"):
        assert needs_full_suite([path]), path
