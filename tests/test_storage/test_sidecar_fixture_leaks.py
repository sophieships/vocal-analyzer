"""Decision 19: the committed sidecar fixtures carry none of the owner's text or dates.

``scripts/redact_sidecars.py`` keeps a string only at a key path its allowlist names
and blanks every other string to ``x``. The first test checks that rule on the
committed files. The second, which needs the owner's data snapshot and so runs only
on her machine, searches the committed files for what the snapshot holds.
"""

from __future__ import annotations

import json
import lzma
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from scripts.redact_sidecars import kept_paths

REPO = Path(__file__).parents[2]
SIDECARS = REPO / "tests" / "fixtures" / "storage" / "sidecars"
SNAPSHOT = Path.home() / "agents/vocal-analyzer/2026-10-23-architecture-design/data-snapshot"
_WORD = re.compile(r"[a-z]{4,}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?)?")
_TRANSCRIPT_KEYS = frozenset({"text", "full_text", "word_text"})
_REFERENCE_KEYS = frozenset({"reference_name", "speaker_reference", "speaker_reference_name"})
# Words the app's own summaries used when the fixtures were made. The fixtures keep those
# summaries, so the words stay in them after the app's text drops them.
_FORMER_APP_WORDS = frozenset({"possible", "strong"})


def _fixture_blobs() -> Iterator[object]:
    for path in sorted(SIDECARS.rglob("*")):
        if path.suffix == ".xz":
            yield json.loads(lzma.decompress(path.read_bytes()))
        elif path.suffix == ".json":
            yield json.loads(path.read_text())


def _strings_by_path(node: object, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, list):
        for item in node:
            yield from _strings_by_path(item, f"{path}[]")
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings_by_path(value, f"{path}.{key}" if path else key)


def _strings_under(node: object, keys: frozenset[str]) -> Iterator[str]:
    for path, value in _strings_by_path(node):
        if path.rsplit(".", 1)[-1].removesuffix("[]") in keys:
            yield value


def test_every_string_off_the_allowlist_is_blanked() -> None:
    kept = kept_paths()
    unblanked = sorted(
        {
            path
            for blob in _fixture_blobs()
            for path, value in _strings_by_path(blob)
            if path not in kept and value.strip("x")
        }
    )

    assert unblanked == []


@pytest.mark.skipif(
    not SNAPSHOT.exists(),
    reason="the owner's data snapshot exists only on her machine",
)
def test_no_word_name_or_date_from_the_snapshot_appears_in_the_fixtures() -> None:
    """Searched for, against the decompressed fixtures:

    - every transcript word of four or more letters, as a whole word, except words
      that also occur in the app's own source under ``src/vocal_analyzer``, because
      app-generated summaries and tooltips are kept and use them;
    - every label, filename and audio file name from the snapshot's ``job.json`` files
      and ``history.json``, and every speaker reference name anywhere in them, the
      results or ``preferences.json``;
    - every date-time and date string in the snapshot's job blobs and
      ``history.json``, and the date part of each.
    """
    jobs = [json.loads(path.read_text()) for path in SNAPSHOT.glob("jobs/*/job.json")]
    results = [json.loads(path.read_text()) for path in SNAPSHOT.glob("jobs/*/result.json")]
    history = json.loads((SNAPSHOT / "history.json").read_text())
    preferences = json.loads((SNAPSHOT / "preferences.json").read_text())

    words = {
        word
        for result in results
        for text in _strings_under(result, _TRANSCRIPT_KEYS)
        for word in _WORD.findall(text.lower())
    }
    app_words = {
        word
        for path in (REPO / "src" / "vocal_analyzer").rglob("*.py")
        for word in _WORD.findall(path.read_text().lower())
    }
    names = {
        name
        for job in jobs
        for name in (job["label"], job["filename"], Path(job["audio_path"] or "").name)
    }
    names |= {
        name
        for row in history
        for name in (row.get("label"), Path(row.get("file_path") or "").name)
    }
    names |= {
        name
        for blob in [*jobs, *results, history, preferences]
        for name in _strings_under(blob, _REFERENCE_KEYS)
    }
    dates = {
        match.group()
        for blob in [*jobs, *results, history]
        for _, text in _strings_by_path(blob)
        for match in _DATE.finditer(text)
    }
    dates |= {stamp[:10] for stamp in dates}
    names -= {"", None}

    fixture_text = "\n".join(json.dumps(blob) for blob in _fixture_blobs())
    fixture_words = set(_WORD.findall(fixture_text.lower()))
    leaked_words = sorted((words - app_words - _FORMER_APP_WORDS) & fixture_words)
    leaked_strings = sorted(
        text for text in names | dates if json.dumps(text)[1:-1] in fixture_text
    )

    # The leak checks below pass vacuously on empty search sets.
    assert words - app_words and names and dates
    assert leaked_words == []
    assert leaked_strings == []
