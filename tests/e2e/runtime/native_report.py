"""Run the native saved-report oracle with the defaults used by a fresh browser profile."""

import hashlib
import json
import sys
from pathlib import Path

import parselmouth
from browser_entry import analyze_json

path = Path(sys.argv[1])
audio = parselmouth.Sound(str(path))
request = {
    "config": {
        "goal_profile": "custom_tracking_only",
        "whisper_model": "small",
        "whisper_backend": "auto",
    },
    "settings": {},
    "preferences": {},
    "provenance": {
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "stored_sha256": None,
        "rerun_of": None,
        "runtime": {"kind": "installed"},
    },
}
print(
    analyze_json(
        json.dumps(request),
        audio.values[0].astype("float32").astype(float),
        audio.sampling_frequency,
        lambda _: None,
        lambda: False,
    )
)
