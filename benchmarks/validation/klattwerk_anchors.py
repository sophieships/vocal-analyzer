"""Exact-target cascade vowels from the pinned klattwerk catalogue."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib.metadata import distribution
from importlib.util import find_spec
from pathlib import Path

from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.reporting import write_json
from benchmarks.validation.synthetic_formants import _hash_file, provenance_path

VERSION = "0.2.0"
REVISION = "ae2f6eef59d342b58e63125f85d638211b5e48c0"
SOURCE_URL = f"https://github.com/sophieships/klattwerk/tree/{REVISION}"


@dataclass(frozen=True)
class KlattwerkFormantAnchor:
    """Catalogue targets and the declared F1/F0 domain of one static vowel."""

    entry_id: str
    vowel: str
    tract: str
    f0_hz: float
    formants_hz: tuple[float, ...]
    bandwidths_hz: tuple[float, ...]
    safe_domain: bool
    tags: tuple[str, ...]
    seed: int | None = None


def require_klattwerk() -> None:
    """Refuse this suite when its optional validation instrument is unavailable."""
    if find_spec("klattwerk") is None:
        raise RuntimeError("klattwerk not installed: uv sync --group anchors")
    from klattwerk import __version__

    if __version__ != VERSION:
        raise RuntimeError(f"klattwerk {VERSION} required, found {__version__}")
    direct_url = distribution("klattwerk").read_text("direct_url.json")
    if (
        direct_url is None
        or json.loads(direct_url).get("vcs_info", {}).get("commit_id") != REVISION
    ):
        raise RuntimeError(f"klattwerk Git revision {REVISION} required: uv sync --group anchors")


def safe_domain(f1_hz: float, f0_hz: float) -> bool:
    """Apply the declared F1/F0 floor for anchor classification."""
    return f1_hz >= max(250, 2.5 * f0_hz)


def anchors() -> tuple[KlattwerkFormantAnchor, ...]:
    """Use the installed, pinned catalogue without copying its tables or rules."""
    require_klattwerk()
    from klattwerk.presets import PROFILES, vowel_bandwidths, vowel_formants

    rows = []
    for tract, profile_name in (("masc", "masc"), ("andro", "androgynous"), ("fem", "fem")):
        profile = PROFILES[profile_name]
        for f0 in (90, 120, 155, 165, 210, 255, 300, 350):
            for vowel in ("u", "o", "a", "i"):
                first_three = vowel_formants(profile, vowel)
                safe = safe_domain(first_three[0], f0)
                tags = [tract, vowel, "safe_domain" if safe else "stress"]
                if vowel in {"u", "o", "a"}:
                    tags.append("back_vowel")
                if f0 >= 210:
                    tags.append("high_f0")
                rows.append(
                    KlattwerkFormantAnchor(
                        entry_id=f"klattwerk-{tract}-{f0}-{vowel}",
                        vowel=vowel,
                        tract=tract,
                        f0_hz=float(f0),
                        formants_hz=(*first_three, *profile.formants[3:]),
                        bandwidths_hz=(*vowel_bandwidths(*first_three), *profile.bandwidths[3:]),
                        safe_domain=safe,
                        tags=tuple(tags),
                    )
                )
    return tuple(rows)


def build_spec(anchor: KlattwerkFormantAnchor) -> dict[str, object]:
    """Build a static, seeded conformance render with fixed source settings."""
    return {
        "schema_version": "klattwerk.voice/v1",
        "model_version": "cascade-klatt-v1",
        "render": {
            "sample_rate_hz": 48000,
            "duration_s": 1.2,
            "source_oversample_factor": 8,
            "seed": anchor.seed
            if anchor.seed is not None
            else int.from_bytes(hashlib.sha256(anchor.entry_id.encode()).digest()[:4]),
            "headroom_policy": "error",
            "output_gain_db": -12.0,
        },
        "source": {
            "f0_hz": anchor.f0_hz,
            "open_quotient": 0.5,
            "tilt_db_at_3khz": 6.0,
            "voicing_gain_db": -6.0,
            "aspiration_gain_db": -60.0,
        },
        "tract": {
            "oral_formants": [
                {"frequency_hz": frequency, "bandwidth_hz": bandwidth}
                for frequency, bandwidth in zip(
                    anchor.formants_hz, anchor.bandwidths_hz, strict=True
                )
            ],
        },
    }


def expected_values(anchor: KlattwerkFormantAnchor) -> dict[str, object]:
    """Include F4 as a diagnostic target; F1-F3 have proposed suite criteria."""
    return {"formants": {f"f{i}_median": f for i, f in enumerate(anchor.formants_hz[:4], 1)}}


def reference_source(anchor: KlattwerkFormantAnchor) -> dict[str, object]:
    """Bind targets to a versioned spec independently of the rendered WAV."""
    require_klattwerk()
    from klattwerk.spec.canonical import spec_sha256

    return {
        "kind": "project_generated_klattwerk_anchor",
        "klattwerk_version": VERSION,
        "klattwerk_revision": REVISION,
        "source_url": SOURCE_URL,
        "spec_sha256": spec_sha256(build_spec(anchor)),
        "safe_domain": anchor.safe_domain,
        "safe_domain_rule": "F1 >= max(250 Hz, 2.5 * F0); F1/F0 floor only",
        "f0_hz": anchor.f0_hz,
        "formants_hz": {f"f{i}": f for i, f in enumerate(anchor.formants_hz, 1)},
        "bandwidths_hz": {f"b{i}": b for i, b in enumerate(anchor.bandwidths_hz, 1)},
        "validation_boundary": (
            "Project-generated synthetic exact-target cascade fixtures; "
            "natural-speech and perceptual validation require separate evidence. "
            "Safe-domain labels describe the F1/F0 floor; stress rows are diagnostic. "
            "F4 is diagnostic and F5 is outside the acoustic identification claim."
        ),
    }


def is_entry_materialized(path: Path) -> bool:
    """Check the cached WAV against its recorded version and byte hash."""
    require_klattwerk()
    if not path.exists() or not provenance_path(path).exists():
        return False
    provenance = json.loads(provenance_path(path).read_text())
    return (
        provenance["reference_source"]["klattwerk_revision"] == REVISION
        and provenance["audio"]["sha256"] == _hash_file(path)
    )


def materialize_entry(
    spec: ArchiveSpec,
    entry: CorpusEntry,
    destination: Path,
    *,
    force: bool = False,
    anchor: KlattwerkFormantAnchor | None = None,
) -> None:
    """Render the reference float WAV and retain its complete input and hashes."""
    require_klattwerk()
    from klattwerk.model.render import render_voice
    from klattwerk.model.wav import write_float32_wav
    from klattwerk.spec.loader import load_voice_spec

    if spec.format != "klattwerk_anchors":
        raise ValueError(f"Unsupported klattwerk format: {spec.format}")
    if anchor is None:
        anchor = next((a for a in anchors() if f"{a.entry_id}.wav" == entry.source_name), None)
    elif entry.source_name != f"{anchor.entry_id}.wav":
        raise ValueError("Registered anchor and entry identity disagree")
    if anchor is None:
        raise FileNotFoundError(f"Undeclared klattwerk fixture {entry.source_name!r}")
    reference = reference_source(anchor)
    if not force and is_entry_materialized(destination):
        previous = json.loads(provenance_path(destination).read_text())
        if previous["reference_source"]["spec_sha256"] == reference["spec_sha256"]:
            return
    document = build_spec(anchor)
    voice = load_voice_spec(json.dumps(document))
    rendered = render_voice(voice)
    destination.parent.mkdir(parents=True, exist_ok=True)
    wav = write_float32_wav(destination, rendered.waveform, voice.render.sample_rate_hz)
    digest = hashlib.sha256(wav).hexdigest()
    write_json(
        provenance_path(destination),
        {
            "source_type": "klattwerk_anchors",
            "archive_key": spec.key,
            "source_name": entry.source_name,
            "reference_source": {**reference, "wav_sha256": digest},
            "spec": document,
            "audio": {"sha256": digest, "size_bytes": len(wav)},
        },
    )
