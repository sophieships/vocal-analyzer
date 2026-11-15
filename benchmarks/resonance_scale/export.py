"""Write a trained resonance scale template set as the engine's packaged artifact.

    uv run --no-sync python -m benchmarks.resonance_scale.export MODEL.npz \
        --corpus "LibriSpeech dev-clean" --license CC-BY-4.0 --speakers 40 \
        --frames 200000 --iterations 12 --seed 0 --trainer "..."

MODEL.npz holds ``mu``, the templates [K, bins] in dB on the engine's grid. Templates are
rounded to 0.01 dB; the artifact states the grid, which the engine checks on load, and
the training provenance given on the command line.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from vocal_analyzer.engine.resonance_scale import (
    TEMPLATES_RESOURCE,
    TEMPLATES_SCHEMA_VERSION,
    grid_description,
    templates_from_artifact,
)

PACKAGED_PATH = Path("src/vocal_analyzer/engine") / TEMPLATES_RESOURCE


def artifact_text(templates: np.ndarray, provenance: dict[str, object]) -> str:
    """The artifact as JSON text, one template per line."""
    payload = {
        "schema_version": TEMPLATES_SCHEMA_VERSION,
        "grid": grid_description(),
        "provenance": provenance | {"template_count": int(templates.shape[0])},
        "templates_db": [[round(float(v), 2) for v in row] for row in templates],
    }
    templates_from_artifact(payload)
    head = json.dumps({k: v for k, v in payload.items() if k != "templates_db"}, indent=2)
    rows = ",\n    ".join(json.dumps(row) for row in payload["templates_db"])
    return f'{head[:-2]},\n  "templates_db": [\n    {rows}\n  ]\n}}\n'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("model", type=Path, help="Trained model .npz with key mu.")
    parser.add_argument("--out", type=Path, default=PACKAGED_PATH)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--license", required=True)
    parser.add_argument("--speakers", type=int, required=True)
    parser.add_argument("--frames", type=int, required=True)
    parser.add_argument("--iterations", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--trainer", required=True, help="What trained the templates.")
    args = parser.parse_args()
    provenance = {
        "corpus": args.corpus,
        "license": args.license,
        "speakers": args.speakers,
        "frames": args.frames,
        "iterations": args.iterations,
        "seed": args.seed,
        "trainer": args.trainer,
    }
    with np.load(args.model) as model:
        templates = np.asarray(model["mu"], dtype=np.float64)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(artifact_text(templates, provenance))


if __name__ == "__main__":
    main()
