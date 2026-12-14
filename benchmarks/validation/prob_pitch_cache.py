"""Fetch the inputs for the offline pitch comparison, separately from scoring."""

import argparse
from collections.abc import Callable
from dataclasses import replace

from benchmarks.archive_cache import download_archive
from benchmarks.download import materialize_manifest
from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.manifest_svd_egg import ARCHIVES
from benchmarks.manifest_vocadito import VOCADITO_MANIFEST
from benchmarks.manifest_world_resynth import WORLD_RESYNTH_MANIFEST
from benchmarks.validation import prob_pitch, ptdb_tug, svd
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

INTERFERERS = {"F01": "sx9", "M01": "sx7"}


def cache_prompts(prompts: dict[str, str], sources: tuple[Callable[[str, str], str], ...]) -> None:
    root = CORPUS_DIR / "ptdb-egg-weight"
    for speaker, utterances in prompts.items():
        for prompt in utterances.split():
            for url in sources:
                source = url(speaker, prompt)
                path = root / source.rsplit("/", 1)[1]
                if not path.is_file():
                    payload, _, _ = ptdb_tug._fetch_bytes(source)
                    ptdb_tug._write_bytes_atomic(path, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voicing", action="store_true", help="Only the paired voicing comparison")
    voicing = parser.parse_args().voicing
    sources = (ptdb_tug.audio_url, ptdb_tug.egg_url)
    cache_prompts(prob_pitch.PTDB_PROMPTS, sources)
    if voicing:
        cache_prompts(INTERFERERS, (ptdb_tug.audio_url,))
    else:
        cache_prompts(prob_pitch.PTDB_HOLDOUT, sources)

    arctic = tuple(e for e in GOLD_STANDARD_MANIFEST.entries if "arctic_egg" in e.tags)
    materialize_manifest(replace(GOLD_STANDARD_MANIFEST, entries=arctic))
    if voicing:
        return

    missing = [
        (entry, path)
        for entry, path in prob_pitch.svd_inputs()
        if not (path.is_file() and svd.egg_path(path).is_file())
    ]
    if missing:
        svd.materialize_entries(
            ARCHIVES["svd_healthy"], missing, CORPUS_DIR / "svd-egg-weight/pitch-members.json"
        )

    materialize_manifest(VOCADITO_MANIFEST)
    materialize_manifest(WORLD_RESYNTH_MANIFEST)
    download_archive(prob_pitch.OPENGLOT_I)


if __name__ == "__main__":
    main()
