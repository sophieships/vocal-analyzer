"""Munson-Dolquist 2025 stimuli: pinned OSF files, the authors' acoustics and listener shares.

The OSF project n3twm (CC BY 4.0) holds 242 sentence WAVs from the 20 speakers of the
Palette of Voices and a workbook with one row per rated stimulus: the authors' own
Praat-based acoustics and the share of each listener group giving each answer to the
gender question. Three values are pinned here: the workbook's SHA256, one SHA256 over
the OSF listing's (name, sha256, size) of the 242 WAVs, and one SHA256 over the joined
stimulus rows. On first use the OSF listing is fetched and checked against the pinned
digest, the workbook is fetched and checked against its pin, and the joined stimulus
manifest (per WAV: OSF URL, SHA256, size, condition, workbook acoustics with empty cells
kept as null, listener shares) is checked against its pin and written into the benchmark
cache. Later loads check the cached rows against the same pin, so they need neither the
workbook nor openpyxl. Each WAV is then checked against its listed SHA256 on download.

The workbook's suffix legend is blank. The paper (Method, "Acoustic Manipulation of the
Stimuli") describes five stimulus types made with Darwin's (2005) Praat script, each with
F0 or the average formants raised or lowered by 10%. Grouping the workbook rows by
suffix reproduces Table 1's /s/ centroid means for X, A, Y, Z and B, its aVTL means
(16.9 / 17.0 / 17.1 / 17.8 / 15.7 cm) to within 0.1 cm, and its F0 means for X, A and B
(130.8 / 118.8 / 142.6 Hz); Y and Z give 136.7 and 127.9 Hz where Table 1 prints 138.1 and
127.2 Hz. These patterns map X, A, Y and Z to original, F0 lowered, F0 raised and formants
lowered. Table 1's
"raised formants" column (suffix B) also has the highest mean F0. On the same speaker's
sentence the workbook's F0 for B is 1.10 times Z's and 1.00 times Y's (median of 11 pairs
each), and our pitch median gives 1.10 and 0.999. B therefore carries F0 raised 10% as
well as formants raised, and is labeled ``f0_formants_raised``.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import urllib.request
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal
from zipfile import ZipFile, is_zipfile

from benchmarks.download_io import _write_json_atomic
from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.transfer import download_pinned_file, download_with_retries, hash_file
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR, DOWNLOADS_DIR

OSF_NODE: Final = "n3twm"
OSF_PROJECT_URL: Final = f"https://osf.io/{OSF_NODE}/"
OSF_ARCHIVE_KEY: Final = "munson_dolquist_osf"
OSF_STORAGE_ZIP: Final = f"https://files.osf.io/v1/resources/{OSF_NODE}/providers/osfstorage/?zip="
OSF_FILES_API_URL: Final = (
    f"https://api.osf.io/v2/nodes/{OSF_NODE}/files/osfstorage/?page%5Bsize%5D=100"
)
LICENSE: Final = "CC-BY-4.0"
PAPER_DOI: Final = "10.1044/2025_JSLHR-24-00756"
ATTRIBUTION: Final = (
    "Munson, B., & Dolquist, D. V. (2025). The Perception of (Trans)masculinity in Speech: "
    "Effects of Acoustic Characteristics and Rater Identity. JSLHR 68(8), 3798-3822. "
    f"https://doi.org/{PAPER_DOI}; stimuli and summary perception data at {OSF_PROJECT_URL} "
    "under CC BY 4.0."
)
WORKBOOK_FILENAME: Final = "MunsonDolquist2025_SummaryPerceptionData.xlsx"
WORKBOOK_SHA256: Final = "53bc44cfd50cf304d830e70d5d3dae99ef090c642ee625568bcc8352da6284e5"
# SHA256 of the UTF-8 lines "<name>\t<sha256>\t<size>\n" for the 242 OSF WAVs, sorted by name.
LISTING_SHA256: Final = "b1f70199409b95e8a457893ab94577533b93259805f15b7704a3e43a8377d169"
# stimuli_digest of the rows that build_manifest_payload joins from the pinned listing and workbook.
STIMULI_SHA256: Final = "079d2ce4d4b2cfb027a01cef7b7f7d83dfb8b329b2272bb5e6d4baccdc589b7e"
MANIFEST_SCHEMA_VERSION: Final = "munson-dolquist-stimuli-v1"

Condition = Literal["original", "f0_lowered", "f0_raised", "formants_lowered", "f0_formants_raised"]
CONDITION_BY_SUFFIX: Final[dict[str, Condition]] = {
    "X": "original",
    "A": "f0_lowered",
    "Y": "f0_raised",
    "Z": "formants_lowered",
    "B": "f0_formants_raised",
}
CONDITION_LABELS: Final[dict[Condition, str]] = {
    "original": "original",
    "f0_lowered": "F0 lowered 10%",
    "f0_raised": "F0 raised 10%",
    "formants_lowered": "formants lowered 10%",
    "f0_formants_raised": "F0 and formants raised 10%",
}
# Workbook column -> manifest key. Empty cells (no /s/, stop or low vowel in the
# sentence) stay null.
ACOUSTIC_COLUMNS: Final[dict[str, str]] = {
    "f0": "f0_hz",
    "sentVTL": "avtl_cm",
    "m1": "s_m1_hz",
    "m2": "s_m2_hz",
    "sentVSD": "vsd_hz",
    "VOT": "vot_ms",
    "rate": "rate_syll_per_s",
    "H1-H2": "h1_h2_db",
}
LISTENER_GROUPS: Final = ("CHF", "CHM", "GSE")
# Only the gender-question columns are carried. The workbook's second question
# (cis/trans categorization) is left out: nothing here infers identity.
GENDER_ANSWERS: Final[dict[str, str]] = {
    "Man": "man",
    "Woman": "woman",
    "OtherGender": "other_gender",
    "no": "not_confident",
}


@dataclass(frozen=True)
class Stimulus:
    """One OSF WAV with its pinned identity and, when rated, the workbook row."""

    filename: str
    url: str
    sha256: str
    size_bytes: int
    speaker: str
    sentence: str
    condition: Condition
    acoustics: dict[str, float | None] | None
    listener_shares: dict[str, dict[str, float]] | None

    @property
    def stem(self) -> str:
        return self.filename.removesuffix(".wav")

    @property
    def rated(self) -> bool:
        return self.listener_shares is not None


def parse_stem(stem: str) -> tuple[str, str, Condition]:
    """Split ``POV_001_sent03_Y`` into speaker ``001``, sentence ``03`` and its condition."""
    prefix, speaker, sentence, suffix = stem.split("_")
    if prefix != "POV" or not sentence.startswith("sent") or suffix not in CONDITION_BY_SUFFIX:
        raise ValueError(f"Unexpected Munson-Dolquist stimulus name: {stem}")
    return speaker, sentence.removeprefix("sent"), CONDITION_BY_SUFFIX[suffix]


def stimuli_cache_path() -> Path:
    return CORPUS_DIR / "munson-dolquist" / "stimuli-v1.json"


def listing_digest(files: Iterable[tuple[str, str, int]]) -> str:
    """SHA256 over (name, sha256, size) rows, the form ``LISTING_SHA256`` pins."""
    lines = "".join(f"{name}\t{sha256}\t{size}\n" for name, sha256, size in sorted(files))
    return hashlib.sha256(lines.encode()).hexdigest()


def stimuli_digest(rows: object) -> str:
    """SHA256 over the joined stimulus rows as sorted, compact JSON; ``STIMULI_SHA256`` pins it."""
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def load_stimuli(path: Path | None = None) -> tuple[Stimulus, ...]:
    """Read the joined stimulus manifest from the cache, building it from OSF on first use.

    The cached rows must match the pinned join, so a warm load reads neither the workbook
    nor the network.
    """
    manifest = path or stimuli_cache_path()
    if not manifest.exists():
        build_stimuli(manifest)
    payload = json.loads(manifest.read_text())
    if payload.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise ValueError(f"{manifest} is not a {MANIFEST_SCHEMA_VERSION} manifest")
    if stimuli_digest(payload["stimuli"]) != STIMULI_SHA256:
        raise ValueError(f"{manifest} differs from the pinned stimulus join; delete it")
    return tuple(Stimulus(**row) for row in payload["stimuli"])


def build_manifest_payload(
    listing: list[dict[str, object]],
    workbook_rows: dict[str, dict[str, object]],
) -> dict[str, object]:
    """Join OSF WAV listing rows to workbook rows by basename.

    ``listing`` rows carry ``name``, ``download``, ``sha256`` and ``size``;
    ``workbook_rows`` maps a workbook ``fileName`` to its row keyed by header.
    WAVs without a workbook row stay in the manifest as unrated continuity rows.
    """
    stimuli: list[dict[str, object]] = []
    joined: set[str] = set()
    for item in sorted(listing, key=lambda row: str(row["name"])):
        name = str(item["name"])
        if not name.endswith(".wav"):
            continue
        stem = name.removesuffix(".wav")
        speaker, sentence, condition = parse_stem(stem)
        row = workbook_rows.get(stem)
        if row is not None:
            joined.add(stem)
        stimuli.append(
            {
                "filename": name,
                "url": str(item["download"]),
                "sha256": str(item["sha256"]),
                "size_bytes": int(str(item["size"])),
                "speaker": speaker,
                "sentence": sentence,
                "condition": condition,
                "acoustics": None if row is None else _acoustics(row),
                "listener_shares": None if row is None else _listener_shares(row),
            }
        )
    unmatched = sorted(set(workbook_rows) - joined)
    if unmatched:
        raise ValueError(f"Workbook rows without an OSF WAV: {', '.join(unmatched)}")
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "source": {
            "osf_project": OSF_PROJECT_URL,
            "license": LICENSE,
            "attribution": ATTRIBUTION,
            "workbook": {"filename": WORKBOOK_FILENAME, "sha256": WORKBOOK_SHA256},
            "listener_shares_unit": "percent of the listener group",
        },
        "stimuli": stimuli,
    }


def _number(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected a number or an empty cell, got {value!r}")
    return float(value)


def _acoustics(row: dict[str, object]) -> dict[str, float | None]:
    return {key: _number(row.get(column)) for column, key in ACOUSTIC_COLUMNS.items()}


def _listener_shares(row: dict[str, object]) -> dict[str, dict[str, float]]:
    shares: dict[str, dict[str, float]] = {}
    for group in LISTENER_GROUPS:
        group_shares: dict[str, float] = {}
        for column, key in GENDER_ANSWERS.items():
            value = _number(row.get(f"{group}-{column}"))
            if value is None:
                raise ValueError(f"Workbook row {row.get('fileName')} lacks {group}-{column}")
            group_shares[key] = value
        shares[group] = group_shares
    return shares


def read_workbook_rows(path: Path) -> dict[str, dict[str, object]]:
    """Read the ``Data`` sheet, keeping the first of the workbook's duplicate headers.

    The sheet repeats ``<group>-no`` for its second question; the first occurrence
    belongs to the gender question.
    """
    try:
        from openpyxl import load_workbook  # type: ignore[import-untyped]
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Reading the Munson-Dolquist workbook needs openpyxl; "
            "run with `uv run --extra perception`"
        ) from exc

    with closing(load_workbook(path, read_only=True, data_only=True)) as workbook:
        rows = workbook["Data"].iter_rows(values_only=True)
        header = [str(cell) for cell in next(rows)]
        first_index: dict[str, int] = {}
        for index, name in enumerate(header):
            first_index.setdefault(name, index)
        result: dict[str, dict[str, object]] = {}
        for values in rows:
            if values[0] is None:
                continue
            result[str(values[0])] = {name: values[index] for name, index in first_index.items()}
    return result


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return bytes(response.read())


def _osf_listing() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    url: str | None = OSF_FILES_API_URL
    while url:
        page = json.loads(_fetch(url))
        for item in page["data"]:
            attributes = item["attributes"]
            rows.append(
                {
                    "name": attributes["name"],
                    "size": attributes["size"],
                    "sha256": attributes["extra"]["hashes"]["sha256"],
                    "download": item["links"]["download"],
                }
            )
        url = page["links"].get("next")
    return rows


def build_stimuli(destination: Path, workbook: Path | None = None) -> None:
    """Check the OSF listing and the workbook against their pins and write the joined manifest."""
    listing = _osf_listing()
    wavs = [row for row in listing if str(row["name"]).endswith(".wav")]
    digest = listing_digest((str(r["name"]), str(r["sha256"]), int(str(r["size"]))) for r in wavs)
    if digest != LISTING_SHA256:
        raise ValueError(f"OSF listing for {OSF_NODE} changed: SHA256 {digest}")
    workbook_path = workbook or DOWNLOADS_DIR / WORKBOOK_FILENAME
    if not _workbook_matches_pin(workbook_path) and not _restore_workbook_from_zip(workbook_path):
        row = next(row for row in listing if row["name"] == WORKBOOK_FILENAME)
        workbook_path.parent.mkdir(parents=True, exist_ok=True)
        spec = ArchiveSpec(
            key="munson_dolquist_workbook",
            url=str(row["download"]),
            format="pinned_http_files",
            expected_digest=WORKBOOK_SHA256,
        )
        download_with_retries(spec, workbook_path)
    payload = build_manifest_payload(listing, read_workbook_rows(workbook_path))
    joined = stimuli_digest(payload["stimuli"])
    if joined != STIMULI_SHA256:
        raise ValueError(f"Joined Munson-Dolquist stimuli changed: SHA256 {joined}")
    _write_json_atomic(destination, payload)


def _workbook_matches_pin(path: Path) -> bool:
    return path.is_file() and hash_file(path, "sha256") == WORKBOOK_SHA256


def cached_wav_matches(entry: CorpusEntry, path: Path) -> bool:
    """Check the size and SHA-256 of a previously materialized WAV."""
    pin = entry.reference_source or {}
    return (
        path.is_file()
        and path.stat().st_size == pin.get("size_bytes")
        and hash_file(path, "sha256") == pin.get("sha256")
    )


def _wav_zip_path() -> Path:
    return DOWNLOADS_DIR / f"{OSF_ARCHIVE_KEY}.zip"


def _restore_workbook_from_zip(destination: Path) -> bool:
    path = _wav_zip_path()
    if not is_zipfile(path):
        return False
    with ZipFile(path) as archive:
        try:
            content = archive.read(WORKBOOK_FILENAME)
        except KeyError:
            return False
    if hashlib.sha256(content).hexdigest() != WORKBOOK_SHA256:
        raise ValueError(f"SHA-256 mismatch for OSF workbook {WORKBOOK_FILENAME}")
    _write_cached_member(destination, content)
    return True


def materialize_wav(spec: ArchiveSpec, entry: CorpusEntry, path: Path, *, force: bool) -> None:
    """Reuse a verified WAV or extract it from the local ZIP before requesting it."""
    if not force and cached_wav_matches(entry, path):
        return
    archive_path = _wav_zip_path()
    if not force and is_zipfile(archive_path):
        with ZipFile(archive_path) as archive:
            if entry.source_name in archive.namelist():
                _copy_pinned_wav(archive, entry, path)
                return
    download_pinned_file(spec, entry, path, force=True)


def materialize_wavs_from_zip(
    targets: list[tuple[CorpusEntry, Path]], *, force: bool = False
) -> None:
    """Fetch the OSF folder as one ZIP and check each WAV against the pinned listing."""
    spec = ArchiveSpec(key=OSF_ARCHIVE_KEY, url=OSF_STORAGE_ZIP, format="zip")
    archive_path = _wav_zip_path()
    if force or not is_zipfile(archive_path):
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        download_with_retries(spec, archive_path)
    with ZipFile(archive_path) as archive:
        for entry, destination in targets:
            _copy_pinned_wav(archive, entry, destination)


def _copy_pinned_wav(archive: ZipFile, entry: CorpusEntry, destination: Path) -> None:
    # OSF streams the folder ZIP on request. The pins cover member bytes rather
    # than the ZIP container, whose headers may vary between downloads.
    pin = entry.reference_source or {}
    try:
        member = archive.getinfo(entry.source_name)
    except KeyError as exc:
        raise FileNotFoundError(f"OSF ZIP lacks pinned WAV {entry.source_name}") from exc
    if member.file_size != pin.get("size_bytes"):
        raise ValueError(f"Unexpected size for OSF WAV {entry.source_name}")
    content = archive.read(member)
    if hashlib.sha256(content).hexdigest() != pin.get("sha256"):
        raise ValueError(f"SHA-256 mismatch for OSF WAV {entry.source_name}")
    _write_cached_member(destination, content)


def _write_cached_member(destination: Path, content: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
