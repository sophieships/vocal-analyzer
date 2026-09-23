from scripts.ci_changes import needs_full_suite, needs_packaged_artifacts


def test_docs_only_skips_full_suite() -> None:
    assert not needs_full_suite(["docs/user/en/pitch.md", "docs/user/layout.html"])


def test_runtime_and_tooling_changes_run_full_suite() -> None:
    for path in ("Dockerfile", "compose.yml", "scripts/install_service.sh", "src/app.py"):
        assert needs_full_suite([path]), path


def test_frontend_changes_verify_built_and_packaged_app() -> None:
    for path in (
        "web/app/main.ts",
        "vite.config.ts",
        "tsconfig.json",
        "package-lock.json",
        "src/vocal_analyzer/web/static/index.html",
    ):
        assert needs_full_suite([path]), path
        assert needs_packaged_artifacts([path]), path
    assert not needs_packaged_artifacts(["docs/deploy/pages-browser-port-spec.md"])


def test_browser_port_sources_run_full_suite_without_packaging() -> None:
    for path in (
        "web/deploy/assemble.mjs",
        "web/browser-speech/binding.cpp",
        "web/browser-runtime/operations.py",
    ):
        assert needs_full_suite([path]), path
        assert not needs_packaged_artifacts([path]), path
