from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ci_corpus_store import STORE_ENV, main

CORPUS = "benchmarks/.cache/corpus"


@pytest.fixture
def store(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "store"
    monkeypatch.setenv(STORE_ENV, str(root))
    return root


def _workspace(tmp_path: Path, monkeypatch, name: str) -> Path:
    workspace = tmp_path / name
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    return workspace


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_second_job_restores_what_the_first_saved(tmp_path: Path, monkeypatch, store) -> None:
    first = _workspace(tmp_path, monkeypatch, "first")
    _write(first / CORPUS / "suite/raw/a.wav", "alpha")
    _write(first / "benchmarks/.cache/downloads/archive.zip", "zip bytes")
    assert main(["save", "corpus-k1", "benchmarks/.cache/downloads", CORPUS]) == 0

    second = _workspace(tmp_path, monkeypatch, "second")
    assert main(["restore", "corpus-k1", "benchmarks/.cache/downloads", CORPUS]) == 0

    assert (second / CORPUS / "suite/raw/a.wav").read_text() == "alpha"
    assert (second / "benchmarks/.cache/downloads/archive.zip").read_text() == "zip bytes"


def test_a_key_restores_only_its_own_files(tmp_path: Path, monkeypatch, store) -> None:
    first = _workspace(tmp_path, monkeypatch, "first")
    _write(first / CORPUS / "a.wav", "alpha")
    main(["save", "corpus-old-sources", CORPUS])

    second = _workspace(tmp_path, monkeypatch, "second")
    assert main(["restore", "corpus-new-sources", CORPUS]) == 0

    assert not (second / CORPUS).exists()


def test_an_unfinished_download_is_neither_saved_nor_restored(
    tmp_path: Path, monkeypatch, store
) -> None:
    first = _workspace(tmp_path, monkeypatch, "first")
    _write(first / CORPUS / "a.wav", "alpha")
    _write(first / CORPUS / "b.wav.x1.tmp", "half of b")
    main(["save", "k", CORPUS])
    _write(store / "k" / CORPUS / "c.wav.x2.tmp", "half of c")

    second = _workspace(tmp_path, monkeypatch, "second")
    main(["restore", "k", CORPUS])

    assert sorted(path.name for path in (second / CORPUS).iterdir()) == ["a.wav"]


def test_a_later_save_adds_new_files_and_replaces_a_changed_one(
    tmp_path: Path, monkeypatch, store, capsys
) -> None:
    workspace = _workspace(tmp_path, monkeypatch, "job")
    _write(workspace / CORPUS / "a.wav", "alpha")
    _write(workspace / CORPUS / "b.wav", "beta")
    main(["save", "k", CORPUS])
    capsys.readouterr()

    _write(workspace / CORPUS / "b.wav", "beta, second take")
    _write(workspace / CORPUS / "c.wav", "gamma")
    main(["save", "k", CORPUS])

    assert capsys.readouterr().out == f"save k {CORPUS}: 2 files copied\n"
    stored = store / "k" / CORPUS
    assert (stored / "a.wav").read_text() == "alpha"
    assert (stored / "b.wav").read_text() == "beta, second take"
    assert (stored / "c.wav").read_text() == "gamma"
    assert sorted(path.name for path in stored.iterdir()) == ["a.wav", "b.wav", "c.wav"]


@pytest.mark.parametrize("path", ["/etc", "../outside"])
def test_a_path_outside_the_working_directory_is_refused(
    tmp_path: Path, monkeypatch, store, path: str
) -> None:
    _workspace(tmp_path, monkeypatch, "job")

    assert main(["save", "k", path]) == 2
    assert not store.exists()
