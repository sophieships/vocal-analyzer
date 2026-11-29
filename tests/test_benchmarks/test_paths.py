from __future__ import annotations

from benchmarks.cache_keys import corpus_cache_key, normalized_cache_key


def test_corpus_cache_key_includes_row_ids_when_no_digest(monkeypatch) -> None:
    from benchmarks import cache_keys
    from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest

    manifest = SuiteManifest(
        name="suite",
        version="v1",
        archives={
            "rows": ArchiveSpec(
                key="rows",
                url="https://example.test/rows",
                format="hf_rows",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="entry-1",
                dataset="dataset",
                archive_key="rows",
                source_name="sample-1.wav",
                speaker_id="speaker-1",
                language="en",
                bucket="baseline",
                expected_stressor="none",
            ),
        ),
    )

    monkeypatch.setattr(cache_keys, "_source_hash", lambda _module_name: "source")
    first = corpus_cache_key("suite", "all", manifest)
    normalized = normalized_cache_key("suite", "all", manifest)

    manifest_with_more_rows = SuiteManifest(
        name="suite",
        version="v1",
        archives=manifest.archives,
        entries=(
            *manifest.entries,
            CorpusEntry(
                entry_id="entry-2",
                dataset="dataset",
                archive_key="rows",
                source_name="sample-2.wav",
                speaker_id="speaker-1",
                language="en",
                bucket="baseline",
                expected_stressor="none",
            ),
        ),
    )
    assert corpus_cache_key("suite", "all", manifest_with_more_rows) != first
    assert normalized_cache_key("suite", "all", manifest_with_more_rows) != normalized


def test_writable_directory_overrides(tmp_path, monkeypatch) -> None:
    import runpy

    from vocal_analyzer.benchmark_reader import paths

    for name in ("ARTIFACTS", "RUNS", "HISTORY"):
        monkeypatch.setenv(f"VOCAL_ANALYZER_{name}_DIR", str(tmp_path / name))
    loaded = runpy.run_path(paths.__file__)
    loaded["ensure_layout"]()
    for name in ("ARTIFACTS", "RUNS", "HISTORY"):
        assert loaded[f"{name}_DIR"] == tmp_path / name
    assert (tmp_path / "RUNS").is_dir()
    assert (tmp_path / "HISTORY").is_dir()
