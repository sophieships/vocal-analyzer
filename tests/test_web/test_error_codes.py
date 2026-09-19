"""Allowlist regression for ApiError(code=...) call sites.

The ``code`` field on ``ApiError`` is documented as a stable
machine-readable slug. The type system can't enforce that today —
``code: str`` accepts anything — so this test walks the AST of the
web modules and asserts every ``ApiError(code=X)`` call site uses one
of the ``CODE_*`` names exported from ``vocal_analyzer.web.errors``.
A typo, a renamed constant, or a future inline-string call site fails
this test.
"""

from __future__ import annotations

import ast
from pathlib import Path

from vocal_analyzer.web import errors

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_ROOT = REPO_ROOT / "src/vocal_analyzer/web"
ALL_WEB_MODULES = sorted(WEB_ROOT.rglob("*.py"))

# realtime_api forwards dynamic error codes over its WebSocket, so its
# ApiError(code=code, ...) site cannot use the HTTP API's CODE_* allowlist.
CODE_CHECK_EXCLUSIONS = {"realtime_api.py"}
WEB_MODULES = [path for path in ALL_WEB_MODULES if path.name not in CODE_CHECK_EXCLUSIONS]

# These are the only modules allowed to render an ApiError. Route modules
# raise RaisedApiError and let the application-level handler render it; the
# shared-secret middleware in security.py renders its 401/403 directly (a
# middleware runs before route dispatch, so it has no RaisedApiError handler
# to defer to). audio_policy.py renders range errors during FileResponse
# dispatch, after Starlette has marked the response as started.
ERROR_RENDERER_MODULES = {
    WEB_ROOT / "app.py",
    WEB_ROOT / "errors.py",
    WEB_ROOT / "security.py",
    WEB_ROOT / "audio_policy.py",
}

# Every CODE_* name exported from web.errors is a known-good slug.
KNOWN_CODE_NAMES = {name for name in dir(errors) if name.startswith("CODE_")}


def _api_error_call_sites(tree: ast.AST) -> list[ast.Call]:
    """Collect every ``ApiError(...)`` call site in a parsed module."""
    sites: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if (isinstance(node.func, ast.Name) and node.func.id == "ApiError") or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "ApiError"
        ):
            sites.append(node)
    return sites


def _api_error_response_call_sites(tree: ast.AST) -> list[ast.Call]:
    """Collect every ``api_error_response(...)`` call site in a module."""
    sites: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if (isinstance(node.func, ast.Name) and node.func.id == "api_error_response") or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "api_error_response"
        ):
            sites.append(node)
    return sites


def test_api_error_call_site_matcher_handles_attribute_callees() -> None:
    tree = ast.parse(
        "from vocal_analyzer.web import errors\n"
        "errors.ApiError(code='not_a_constant', message='bad', status=500)\n"
    )

    sites = _api_error_call_sites(tree)

    assert len(sites) == 1


def test_every_apierror_uses_known_code_constant() -> None:
    assert KNOWN_CODE_NAMES, "no CODE_* exports found in web.errors"

    failures: list[str] = []
    for module_path in WEB_MODULES:
        source = module_path.read_text()
        tree = ast.parse(source, filename=str(module_path))
        for call in _api_error_call_sites(tree):
            code_arg = next(
                (kw.value for kw in call.keywords if kw.arg == "code"),
                None,
            )
            location = f"{module_path}:{call.lineno}"
            if code_arg is None:
                failures.append(
                    f"{location}: ApiError(...) without explicit code= keyword",
                )
                continue
            if isinstance(code_arg, ast.Name):
                if code_arg.id not in KNOWN_CODE_NAMES:
                    failures.append(
                        f"{location}: ApiError(code={code_arg.id}) is not a "
                        f"known CODE_* constant from web.errors",
                    )
            elif isinstance(code_arg, ast.Constant) and isinstance(
                code_arg.value,
                str,
            ):
                failures.append(
                    f"{location}: ApiError(code={code_arg.value!r}) uses an "
                    f"inline string literal — must use a CODE_* constant",
                )
            else:
                # Any other expression (function call, attribute access, etc.)
                # is unexpected for now and worth flagging for review.
                failures.append(
                    f"{location}: ApiError(code=...) uses an unsupported "
                    f"expression form ({type(code_arg).__name__})",
                )

    assert not failures, "ApiError code allowlist violations:\n" + "\n".join(
        failures,
    )


def test_only_error_renderers_call_api_error_response() -> None:
    failures: list[str] = []
    for module_path in ALL_WEB_MODULES:
        if module_path in ERROR_RENDERER_MODULES:
            continue
        source = module_path.read_text()
        tree = ast.parse(source, filename=str(module_path))
        failures.extend(
            f"{module_path}:{call.lineno}: route modules must raise RaisedApiError"
            for call in _api_error_response_call_sites(tree)
        )

    assert not failures, "api_error_response call sites outside renderers:\n" + "\n".join(
        failures,
    )
