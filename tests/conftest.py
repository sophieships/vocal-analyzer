"""Shared test fixtures — data-root isolation and synthetic audio."""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Must run before anything imports ``vocal_analyzer``: DEFAULT_DATA_ROOT is
# resolved once at import, and tests that build the app without patching the
# job store would otherwise write into the owner's real sessions (#567).
# xdist workers inherit the controller's environment, so the whole run shares
# one directory and only the process that created it removes it.
_ISOLATION_ENV_VARS = ("VOCAL_ANALYZER_DATA_DIR", "VOCAL_ANALYZER_CONFIG_DIR")
if not all(os.environ.get(name, "").strip() for name in _ISOLATION_ENV_VARS):
    _isolated_root = Path(tempfile.mkdtemp(prefix="vocal-analyzer-tests-"))
    atexit.register(shutil.rmtree, _isolated_root, ignore_errors=True)
    os.environ.setdefault("VOCAL_ANALYZER_DATA_DIR", str(_isolated_root / "data"))
    os.environ.setdefault("VOCAL_ANALYZER_CONFIG_DIR", str(_isolated_root / "config"))
# Starlette's TestClient sends ``Host: testserver``; the app serves only the names it is
# told to (web.security), so tests name it the way an operator names a tailnet host.
os.environ.setdefault("VOCAL_ALLOWED_HOSTS", "testserver")

# Whisper loaders and doctor read cached models from the Hugging Face cache; an empty
# cache per process keeps the developer's downloaded models out of every test.
_hf_cache_root = Path(tempfile.mkdtemp(prefix="vocal-analyzer-tests-hf-"))
atexit.register(shutil.rmtree, _hf_cache_root, ignore_errors=True)
os.environ["HF_HUB_CACHE"] = str(_hf_cache_root)

import socket  # noqa: E402
from collections.abc import Callable  # noqa: E402

import numpy as np  # noqa: E402
import parselmouth  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _refuse_live_data_root() -> None:
    """Fail the run if any durable store still resolves the real user directories."""
    from platformdirs import user_config_dir

    from vocal_analyzer.config import get_config_path
    from vocal_analyzer.storage import paths
    from vocal_analyzer.web.preferences import get_preferences_path

    live_data = paths.platform_data_root().resolve()
    live_config = Path(user_config_dir(paths.DATA_APP_NAME)).resolve()
    resolved = {
        "DEFAULT_DATA_ROOT": paths.DEFAULT_DATA_ROOT,
        "config.toml": get_config_path(),
        "preferences.json": get_preferences_path(),
    }
    for label, path in resolved.items():
        actual = path.resolve()
        for live in (live_data, live_config):
            if actual == live or live in actual.parents:
                pytest.exit(
                    f"{label} resolves to the live user directory ({actual}); "
                    "vocal_analyzer was imported before tests/conftest.py set "
                    "the isolation environment.",
                    returncode=3,
                )


@pytest.fixture
def hf_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Point the Hugging Face cache at an empty folder; the returned function caches a
    snapshot of ``repo_id`` holding ``files`` and returns the snapshot folder."""
    constants = pytest.importorskip("huggingface_hub.constants")

    cache = tmp_path / "hf-hub"
    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(cache))

    def add(repo_id: str, files: tuple[str, ...]) -> Path:
        repo = cache / ("models--" + repo_id.replace("/", "--"))
        (repo / "refs").mkdir(parents=True)
        (repo / "refs" / "main").write_text("abc123")
        snapshot = repo / "snapshots" / "abc123"
        snapshot.mkdir(parents=True)
        for name in files:
            (snapshot / name).write_text("{}")
        return snapshot

    return add


@pytest.fixture
def network_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any attempt to open a network connection fail the test."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the test opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def sine_200hz() -> parselmouth.Sound:
    """A 200 Hz sine wave — clearly in the feminine F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def sine_120hz() -> parselmouth.Sound:
    """A 120 Hz sine wave — clearly in the masculine F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 120 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def sine_170hz() -> parselmouth.Sound:
    """A 170 Hz sine wave — in the androgynous F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 170 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def short_sine() -> parselmouth.Sound:
    """A very short sine wave (0.5s) — below minimum duration."""
    sr = 44100
    duration = 0.5
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def silence() -> parselmouth.Sound:
    """Pure silence — no voiced frames."""
    sr = 44100
    duration = 2.0
    samples = np.zeros(int(sr * duration))
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture(scope="session")
def cmu_slt_flac(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """FLAC encoding of spikes/fixtures/cmu-slt-a0001.wav; fails when ffmpeg is missing."""
    from scripts.encode_flac_fixture import encode_flac_fixture

    return encode_flac_fixture(tmp_path_factory.mktemp("flac") / "cmu-slt-a0001.flac")
