"""The jsdom scenario harness behind the Progress and Practice DOM tests.

``tests/web_golden/surface_render.mjs`` boots the app shell, seeds the boot-time fetch bodies from
a JSON scenario under ``tests/fixtures/web/surfaces``, and serializes the target surface.
``render_all`` renders every scenario in one node process; the ``rendered_scenarios`` fixture in
``conftest.py`` runs it once per session, and ``scenario_dom`` returns one scenario's DOM.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "surface_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
SCENARIO_DIR = REPO_ROOT / "tests" / "fixtures" / "web" / "surfaces"
STATIC_DIR = REPO_ROOT / "src" / "vocal_analyzer" / "web" / "static"


def require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors ``test_dom_golden.py``: locally the test skips cleanly when
    the contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of
    silently passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install "
                "node and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Progress/Practice DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def render_all() -> dict[str, str]:
    """Render every scenario fixture in ONE node process, keyed by basename.

    The old process stayed alive for the page's ~4s cold-boot fallback timer after
    its useful work. The harness accepts every scenario at once, renders each
    in its own fresh JSDOM sequentially, and closes every window after
    serialization. ``require_runtime`` runs here; a ``pytest.skip`` inside it
    skips every test that uses the rendered scenarios.
    """
    require_runtime()
    scenario_paths = sorted(SCENARIO_DIR.glob("*.json"))
    if not scenario_paths:
        raise AssertionError(f"no scenario fixtures found under {SCENARIO_DIR}")
    # --no-sparkplug: under CPU contention Node 24's V8 sometimes segfaults
    # (rc -11) in a major GC started from a Sparkplug baseline-code prologue
    # (ClearStaleLeftTrimmedPointerVisitor, #736). Without the baseline tier
    # that code path is never taken.
    argv = ["node", "--no-sparkplug", str(HARNESS_ENTRYPOINT)]
    try:
        proc = subprocess.run(
            [*argv, *[str(p) for p in scenario_paths]],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise AssertionError(
            f"surface_render harness timed out after 120s.\n--- partial stderr ---\n{stderr}"
        ) from exc
    if proc.returncode != 0:
        raise AssertionError(
            f"surface_render harness exited non-zero (rc={proc.returncode}).\n"
            f"--- stderr ---\n{proc.stderr}"
        )
    if proc.stderr.strip():
        # The harness routes jsdom/console errors and warns to stderr; any
        # output there is a script-load or boot-fetch regression the harness
        # is no longer suppressing, so fail loudly (same contract as the
        # analyzer golden).
        raise AssertionError(
            "surface_render harness emitted unexpected stderr "
            "(any output here indicates a script-load or runtime warning "
            "the harness no longer suppresses):\n" + proc.stderr
        )
    return json.loads(proc.stdout)


def scenario_dom(rendered_scenarios: dict[str, str], scenario: str) -> str:
    """Return one scenario's serialized DOM from the batch render map."""
    if scenario not in rendered_scenarios:
        raise AssertionError(
            f"scenario {scenario!r} missing from the render map "
            f"(rendered: {sorted(rendered_scenarios)})"
        )
    return rendered_scenarios[scenario]


@dataclass
class Shown:
    """One List row, Notice or Undo bar of a serialized surface, read as a user would."""

    kind: str
    attrs: dict[str, str]
    hidden: bool
    parts: dict[str, str] = field(default_factory=dict)
    controls: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)

    @property
    def state(self) -> str:
        return self.attrs.get("data-row-state", "")

    def part(self, name: str) -> str:
        return " ".join(self.parts.get(name, "").split())


# An open element: its tag, whether it is hidden, the block it starts, the parts it names and,
# for a button without an aria-label, the text gathered so far.
_Open = tuple[str, bool, "Shown | None", list[tuple["Shown", str]], list[str] | None]


class _Surface(HTMLParser):
    """Collects rows (`data-row-state`), Notices (`va-notice`) and Undo bars (`va-undo`).

    For each it keeps the text of its named parts (`va-row__name`, `va-notice__title`, …, keyed
    without the block prefix) and every button by its accessible name.
    """

    _VOID: ClassVar[frozenset[str]] = frozenset(
        {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
    )
    _BLOCKS: ClassVar[dict[str, str]] = {"va-notice": "notice", "va-undo": "undo"}

    def __init__(self) -> None:
        super().__init__()
        self._stack: list[_Open] = []
        self.found: list[Shown] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._VOID:
            return
        attr = {key: value or "" for key, value in attrs}
        classes = attr.get("class", "").split()
        hidden = bool(self._stack and self._stack[-1][1]) or "hidden" in attr
        kind = (
            "row"
            if "data-row-state" in attr
            else next((self._BLOCKS[c] for c in classes if c in self._BLOCKS), None)
        )
        shown = Shown(kind, attr, hidden) if kind else None
        if shown:
            self.found.append(shown)
        owners = [s for _, _, s, _, _ in self._stack if s] + ([shown] if shown else [])
        named = [
            (owner, c.split("__", 1)[1]) for owner in owners[-1:] for c in classes if "__" in c
        ]
        button = [] if tag in ("button", "a") else None
        if button is not None and owners:
            label = attr.get("aria-label")
            if label:
                owners[-1].controls.append(label)
                if "disabled" in attr:
                    owners[-1].disabled.append(label)
                button = None
            elif "disabled" in attr:
                button.append("\0disabled")
        self._stack.append((tag, hidden, shown, named, button))

    def handle_endtag(self, tag: str) -> None:
        if not self._stack or self._stack[-1][0] != tag:
            return
        _, _, _, _, button = self._stack.pop()
        owners = [s for _, _, s, _, _ in self._stack if s]
        if button is not None and owners:
            disabled = "\0disabled" in button
            text = " ".join("".join(b for b in button if b != "\0disabled").split())
            owners[-1].controls.append(text)
            if disabled:
                owners[-1].disabled.append(text)

    def handle_data(self, data: str) -> None:
        for _, _, _, named, button in self._stack:
            for owner, name in named:
                owner.parts[name] = owner.parts.get(name, "") + data
            if button is not None:
                button.append(data)


def surface(dom: str) -> list[Shown]:
    """Every row, Notice and Undo bar in `dom`, in document order."""
    parser = _Surface()
    parser.feed(dom)
    return parser.found


def list_rows(dom: str) -> list[tuple[str, str, str]]:
    """The shown rows as (state, name, caption)."""
    return [
        (row.state, row.part("name"), row.part("caption"))
        for row in surface(dom)
        if row.kind == "row" and not row.hidden
    ]


def notices(dom: str) -> list[Shown]:
    return [n for n in surface(dom) if n.kind == "notice" and not n.hidden]
