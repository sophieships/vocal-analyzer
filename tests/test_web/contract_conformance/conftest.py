"""Observe deliberate API errors while retaining the shared hermetic client."""

import pytest

from ._harness import PROFILE, SEED


def pytest_collection_modifyitems(items):
    # CONTRACT_EXAMPLES sets how long a sweep test runs, so no fixed limit fits it.
    if PROFILE == "sweep":
        for item in items:
            item.add_marker(pytest.mark.timeout(0))


@pytest.fixture(autouse=True)
def contract_error_provenance(monkeypatch):
    from vocal_analyzer.web import app

    monkeypatch.setattr(app, "check_frontend_bundle", lambda *_args: None)
    original = app._api_exception_handler

    async def observed(request, exc):
        response = await original(request, exc)
        if exc.error.code:
            response.headers["x-contract-api-error"] = exc.error.code
        return response

    monkeypatch.setattr(app, "_api_exception_handler", observed)


@pytest.fixture(scope="session", autouse=True)
def report_sweep_seed():
    if PROFILE == "sweep":
        print(f"CONTRACT_SEED={SEED}")
