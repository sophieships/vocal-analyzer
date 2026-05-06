from __future__ import annotations

import json
from pathlib import Path

from vocal_analyzer.web.app import create_app


def test_committed_openapi_matches_app_schema() -> None:
    committed = json.loads(Path("docs/api/openapi.json").read_text())

    assert committed == create_app().openapi()


def test_openapi_documents_v1_paths_only() -> None:
    schema = create_app().openapi()
    paths = set(schema["paths"])

    assert "/api/v1/health" in paths
    assert "/api/health" not in paths
    assert all(path.startswith("/api/v1/") for path in paths if path.startswith("/api/"))
