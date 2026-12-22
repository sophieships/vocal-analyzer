"""The shape of the user-guide references in ``METRIC_DOCS``."""

from __future__ import annotations

from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href


def test_docs_registry_has_no_empty_references() -> None:
    """A blank value would produce a broken ``/docs/`` URL."""
    blanks = [key for key, ref in METRIC_DOCS.items() if not ref]
    assert not blanks, f"Metric docs pointers must not be empty: {blanks}"


def test_docs_registry_references_use_expected_shape() -> None:
    """Values must be ``<slug>`` or ``<slug>#<anchor>`` — never absolute URLs."""
    for key, ref in METRIC_DOCS.items():
        assert not ref.startswith("/"), (
            f"METRIC_DOCS[{key!r}] should be a slug, not an absolute URL: {ref!r}"
        )
        assert not ref.startswith("http"), (
            f"METRIC_DOCS[{key!r}] should be a slug, not an external URL: {ref!r}"
        )
        slug = ref.split("#", 1)[0]
        assert slug, f"METRIC_DOCS[{key!r}] has an empty slug: {ref!r}"


def test_docs_href_returns_none_for_unknown_key() -> None:
    assert docs_href("definitely-not-a-real-metric") is None
