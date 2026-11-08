"""Download audio rows from the Hugging Face datasets-server rows endpoint."""

from __future__ import annotations

import logging
import shutil
import tempfile
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from benchmarks.archive_members import _member_name_matches, _raw_entry_path
from benchmarks.download_io import _fetch_json, _provenance_path, _write_json_atomic
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.transfer import hash_file

logger = logging.getLogger(__name__)

MAX_HF_ROWS_STALLED_PAGE_REPEATS = 3


def _hf_rows_context(
    spec: ArchiveSpec,
    *,
    offset: int,
    row_idx: int | None = None,
) -> dict[str, str | int]:
    query = urllib.parse.parse_qs(urllib.parse.urlparse(spec.url).query)
    context: dict[str, str | int] = {
        "archive_key": spec.key,
        "dataset": query.get("dataset", ["<unknown>"])[0],
        "config": query.get("config", ["<unknown>"])[0],
        "split": query.get("split", ["<unknown>"])[0],
        "offset": offset,
    }
    if row_idx is not None:
        context["row_idx"] = row_idx
    return context


def _format_hf_rows_context(context: dict[str, str | int]) -> str:
    parts = [
        f"archive_key={context['archive_key']}",
        f"dataset={context['dataset']}",
        f"config={context['config']}",
        f"split={context['split']}",
        f"offset={context['offset']}",
    ]
    row_idx = context.get("row_idx")
    if row_idx is not None:
        parts.append(f"row_idx={row_idx}")
    return ", ".join(parts)


def _hf_rows_error(
    spec: ArchiveSpec,
    *,
    offset: int,
    row_idx: int | None,
    detail: str,
) -> ValueError:
    context = _format_hf_rows_context(_hf_rows_context(spec, offset=offset, row_idx=row_idx))
    return ValueError(f"Malformed Hugging Face rows payload ({context}): {detail}")


def _validated_hf_rows_payload(
    payload: object,
    spec: ArchiveSpec,
    *,
    offset: int,
) -> list[dict[str, object]]:
    if not isinstance(payload, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=None,
            detail=f"expected a JSON object, got {type(payload).__name__}",
        )
    rows = payload.get("rows")
    if not isinstance(rows, list):
        actual_type = type(rows).__name__ if rows is not None else "NoneType"
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=None,
            detail=f"expected top-level rows to be a list, got {actual_type}",
        )
    validated: list[dict[str, object]] = []
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            raise _hf_rows_error(
                spec,
                offset=offset,
                row_idx=index,
                detail=f"expected each rows item to be an object, got {type(item).__name__}",
            )
        validated.append(item)
    return validated


def _validated_hf_row(
    spec: ArchiveSpec,
    *,
    offset: int,
    item: dict[str, object],
    row_fallback_idx: int,
) -> tuple[int, dict[str, object], str, str]:
    raw_row_idx = item.get("row_idx")
    row_idx = raw_row_idx if isinstance(raw_row_idx, int) else row_fallback_idx
    row = item.get("row")
    if not isinstance(row, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=f"expected row to be an object, got {type(row).__name__}",
        )

    row_id = row.get("id")
    if not isinstance(row_id, str) or not row_id.strip():
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.id must be a non-empty string so we can match it to "
                f"manifest source_name values; got {row_id!r}"
            ),
        )

    audio = row.get("audio")
    if not isinstance(audio, list) or not audio:
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                f"row.audio must be a non-empty list so we can fetch the clip bytes; got {audio!r}"
            ),
        )
    first_audio = audio[0]
    if not isinstance(first_audio, dict):
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.audio[0] must be an object containing src/type fields; "
                f"got {type(first_audio).__name__}"
            ),
        )
    audio_src = first_audio.get("src")
    if not isinstance(audio_src, str) or not audio_src.strip():
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(f"row.audio[0].src must be a non-empty string download URL; got {audio_src!r}"),
        )
    parsed_audio_src = urllib.parse.urlparse(audio_src)
    if parsed_audio_src.scheme not in {"http", "https"}:
        raise _hf_rows_error(
            spec,
            offset=offset,
            row_idx=row_idx,
            detail=(
                "row.audio[0].src must use http or https so benchmark downloads stay "
                f"network-only and auditable; got {audio_src!r}"
            ),
        )
    return row_idx, row, row_id, audio_src


def _download_hf_audio_with_provenance(
    spec: ArchiveSpec,
    destination: Path,
    *,
    offset: int,
    row_idx: int,
    row_id: str,
    audio_src: str,
    source_name: str,
) -> None:
    request = urllib.request.Request(
        audio_src,
        headers={"User-Agent": "vocal-analyzer-benchmarks"},
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=destination.parent,
        prefix=f"{destination.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)

    response_url = audio_src
    headers: dict[str, object] = {}
    context = _hf_rows_context(spec, offset=offset, row_idx=row_idx)
    try:
        try:
            with urllib.request.urlopen(request) as response, temporary_path.open("wb") as target:
                shutil.copyfileobj(response, target)
                response_url = response.geturl() if hasattr(response, "geturl") else audio_src
                headers = {
                    "content_type": response.headers.get("Content-Type"),
                    "content_length": response.headers.get("Content-Length"),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download Hugging Face audio "
                f"({_format_hf_rows_context(context)}, row_id={row_id}) "
                f"from {audio_src}: {exc}"
            ) from exc

        temporary_path.replace(destination)
        provenance_path = _provenance_path(destination)
        try:
            _write_json_atomic(
                provenance_path,
                {
                    "source_type": "huggingface_rows",
                    "archive_key": spec.key,
                    "rows_endpoint": spec.url,
                    "dataset": context["dataset"],
                    "config": context["config"],
                    "split": context["split"],
                    "offset": offset,
                    "row_idx": row_idx,
                    "row_id": row_id,
                    "source_name": source_name,
                    "local_filename": destination.name,
                    "downloaded_at": datetime.now(UTC).isoformat(),
                    "audio": {
                        "requested_url": audio_src,
                        "response_url": response_url,
                        **headers,
                        "sha256": hash_file(destination, "sha256"),
                        "size_bytes": destination.stat().st_size,
                    },
                },
            )
        except OSError as exc:
            logger.warning(
                "Failed to write Hugging Face provenance sidecar %s: %s",
                provenance_path,
                exc,
            )
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _copy_hf_rows_entries(
    spec: ArchiveSpec,
    manifest: SuiteManifest,
    entries: list[CorpusEntry],
    *,
    batch_size: int = 100,
) -> dict[str, str]:
    remaining = {entry.entry_id: (entry, _raw_entry_path(manifest, entry)) for entry in entries}
    resolved: dict[str, str] = {}
    offset = 0
    previous_page_marker: tuple[tuple[int, str], ...] | None = None
    seen_page_markers: set[tuple[tuple[int, str], ...]] = set()
    stalled_page_repeats = 0
    while remaining:
        remaining_before_page = len(remaining)
        payload = _fetch_json(f"{spec.url}&offset={offset}&length={batch_size}")
        rows = _validated_hf_rows_payload(payload, spec, offset=offset)
        if not rows:
            break
        current_page_marker: list[tuple[int, str]] = []
        for row_fallback_idx, item in enumerate(rows):
            row_idx, _row, row_id, audio_src = _validated_hf_row(
                spec,
                offset=offset,
                item=item,
                row_fallback_idx=row_fallback_idx,
            )
            current_page_marker.append((row_idx, row_id))
            matches = [
                entry_id
                for entry_id, (entry, _) in remaining.items()
                if _member_name_matches(f"{row_id}.wav", entry.source_name)
            ]
            if not matches:
                continue

            for entry_id in matches:
                entry, destination = remaining.pop(entry_id)
                _download_hf_audio_with_provenance(
                    spec,
                    destination,
                    offset=offset,
                    row_idx=row_idx,
                    row_id=row_id,
                    audio_src=audio_src,
                    source_name=entry.source_name,
                )
                resolved[entry.entry_id] = str(destination)
        page_marker = tuple(current_page_marker)
        if page_marker == previous_page_marker:
            raise RuntimeError(
                "Aborting Hugging Face rows pagination for "
                f"{spec.key} at offset {offset}: received repeated page marker "
                f"{page_marker} twice in a row"
            )
        if len(remaining) < remaining_before_page or page_marker not in seen_page_markers:
            stalled_page_repeats = 0
        else:
            stalled_page_repeats += 1
            if stalled_page_repeats >= MAX_HF_ROWS_STALLED_PAGE_REPEATS:
                raise RuntimeError(
                    "Aborting Hugging Face rows pagination for "
                    f"{spec.key} at offset {offset}: page markers repeated without "
                    f"meaningful progress {stalled_page_repeats} times; "
                    f"last page marker was {page_marker}"
                )
        seen_page_markers.add(page_marker)
        previous_page_marker = page_marker
        offset += len(rows)

    if remaining:
        missing = ", ".join(entry.source_name for entry, _ in remaining.values())
        raise FileNotFoundError(f"Could not find {missing} via rows endpoint {spec.key}")
    return resolved
