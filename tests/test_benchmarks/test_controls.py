from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from benchmarks import controls


class _FakeSavedSound:
    def save(self, path: str, _format: object) -> None:
        output_path = Path(path)
        assert output_path.parent.exists()
        output_path.write_bytes(b"wav")


class _FakeSound:
    def resample(self, _sample_rate: int, _precision: int) -> _FakeSavedSound:
        return _FakeSavedSound()

    def get_total_duration(self) -> float:
        return 1.0

    def extract_part(
        self,
        *,
        from_time: float,
        to_time: float,
        preserve_times: bool,
    ) -> _FakeSavedSound:
        assert from_time == 0.0
        assert to_time == 1.0
        assert preserve_times is False
        return _FakeSavedSound()


def test_low_sr_variant_creates_parent_directory(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(controls.parselmouth, "Sound", lambda _path: _FakeSound())

    output_path = tmp_path / "nested" / "control.wav"
    controls._low_sr_variant(tmp_path / "input.wav", output_path)

    assert output_path.exists()


def test_short_variant_creates_parent_directory(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(controls.parselmouth, "Sound", lambda _path: _FakeSound())

    output_path = tmp_path / "nested" / "control.wav"
    controls._short_variant(tmp_path / "input.wav", output_path)

    assert output_path.exists()


def test_stereo_offset_variant_delays_right_channel(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    fake_sound = SimpleNamespace(
        values=np.array([[1.0, 2.0, 3.0, 4.0]]),
        sampling_frequency=1000,
    )
    monkeypatch.setattr(controls.parselmouth, "Sound", lambda _path: fake_sound)
    monkeypatch.setattr(
        controls,
        "_save_wav",
        lambda samples, sample_rate, destination: captured.update(
            samples=samples,
            sample_rate=sample_rate,
            destination=destination,
        ),
    )

    controls._stereo_offset_variant(
        tmp_path / "input.wav",
        tmp_path / "nested" / "control.wav",
        delay_ms=1.0,
    )

    assert captured["sample_rate"] == 1000
    samples = captured["samples"]
    assert isinstance(samples, np.ndarray)
    assert samples.tolist() == [[1.0, 2.0, 3.0, 4.0], [0.0, 1.0, 2.0, 3.0]]


def test_room_response_variant_preserves_duration(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    impulse = np.zeros(80)
    impulse[0] = 1.0
    fake_sound = SimpleNamespace(
        values=np.array([impulse]),
        sampling_frequency=1000,
    )
    monkeypatch.setattr(controls.parselmouth, "Sound", lambda _path: fake_sound)
    monkeypatch.setattr(
        controls,
        "_save_wav",
        lambda samples, sample_rate, destination: captured.update(
            samples=samples,
            sample_rate=sample_rate,
            destination=destination,
        ),
    )

    controls._room_response_variant(
        tmp_path / "input.wav",
        tmp_path / "nested" / "control.wav",
        wet_mix=0.4,
        decay_ms=80,
    )

    samples = captured["samples"]
    assert isinstance(samples, np.ndarray)
    assert samples.shape == (1, 80)
    assert samples[0, 0] == pytest.approx(0.6)
    assert np.count_nonzero(samples[0, 1:]) > 0
    for reflection_index in (13, 37, 61):
        assert samples[0, reflection_index] > samples[0, reflection_index - 1]
    assert np.max(np.abs(samples)) < 1.0


def test_room_response_variant_normalizes_loud_input(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    fake_sound = SimpleNamespace(
        values=np.array([[2.0, 2.0, 2.0]]),
        sampling_frequency=1000,
    )
    monkeypatch.setattr(controls.parselmouth, "Sound", lambda _path: fake_sound)
    monkeypatch.setattr(
        controls,
        "_save_wav",
        lambda samples, sample_rate, destination: captured.update(
            samples=samples,
            sample_rate=sample_rate,
            destination=destination,
        ),
    )

    controls._room_response_variant(
        tmp_path / "input.wav",
        tmp_path / "nested" / "control.wav",
        wet_mix=0.4,
        decay_ms=80,
    )

    samples = captured["samples"]
    assert isinstance(samples, np.ndarray)
    assert np.max(np.abs(samples)) == pytest.approx(0.98)


def test_mulaw_transcode_invokes_ffmpeg(monkeypatch, tmp_path: Path) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(controls, "_require_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        controls.subprocess,
        "run",
        lambda cmd, **_kwargs: calls.append(cmd) or SimpleNamespace(returncode=0),
    )

    output_path = tmp_path / "nested" / "control.wav"
    controls._mulaw_transcode(tmp_path / "input.wav", output_path)

    assert output_path.parent.exists()
    assert calls == [
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(tmp_path / "input.wav"),
            "-codec:a",
            "pcm_mulaw",
            str(output_path),
        ]
    ]


def test_generate_controls_uses_table_driven_builder(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, Path]] = []
    control = controls.DerivedControl(
        control_id="control-mp3-cmu-slt-a0001",
        base_entry_id="base",
        output_name="out.wav",
        format="wav",
        description="test control",
    )

    monkeypatch.setattr(controls, "DERIVED_CONTROLS", (control,))
    monkeypatch.setattr(controls, "ensure_layout", lambda: None)
    monkeypatch.setattr(
        controls,
        "_load_base_audio",
        lambda base_entry_ids: {"base": tmp_path / "input.wav"},
    )
    monkeypatch.setattr(
        controls,
        "CONTROL_BUILDERS",
        {"control-mp3-cmu-slt-a0001": lambda src, dest: calls.append((src, dest))},
    )
    monkeypatch.setattr(controls, "controls_dir", lambda: tmp_path)

    rows = controls.generate_controls(force=True)

    assert rows == [{**control.__dict__, "path": str(tmp_path / "out.wav")}]
    assert calls == [(tmp_path / "input.wav", tmp_path / "out.wav")]


def test_controls_for_subset_smoke_returns_only_ci_control() -> None:
    assert [control.control_id for control in controls.controls_for_subset("smoke")] == [
        "control-mp3-cmu-slt-a0001",
        "control-low-sr-cmu-clb-a0010",
        "control-noise-cmu-rms-a0010",
        "control-clipped-ravdess-actor01-neutral",
        "control-short-cmu-slt-a0030",
        "control-boundary-cmu-bdl-a0001-165hz",
        "control-high-f0-cmu-bdl-a0001-220hz",
    ]


def test_controls_for_subset_robustness_returns_all_controls() -> None:
    assert controls.controls_for_subset("robustness") == controls.DERIVED_CONTROLS


def test_sweep_expansion_is_deterministic_and_unique() -> None:
    control_ids = [control.control_id for control in controls.DERIVED_CONTROLS]

    assert control_ids == [
        control.control_id
        for sweep in controls.CONTROL_SWEEPS
        for control in sweep.controls
    ]
    assert len(control_ids) == len(set(control_ids))
    assert control_ids == [
        "control-mp3-cmu-slt-a0001",
        "control-mp3-32k-cmu-slt-a0001",
        "control-mp3-64k-cmu-slt-a0001",
        "control-mp3-128k-cmu-slt-a0001",
        "control-mulaw-cmu-slt-a0001",
        "control-low-sr-cmu-clb-a0010",
        "control-16khz-cmu-clb-a0010",
        "control-22khz-cmu-clb-a0010",
        "control-noise-cmu-rms-a0010",
        "control-noise-medium-cmu-rms-a0010",
        "control-noise-heavy-cmu-rms-a0010",
        "control-clipped-ravdess-actor01-neutral",
        "control-clipped-hard-ravdess-actor01-neutral",
        "control-clipped-soft-ravdess-actor01-neutral",
        "control-short-cmu-slt-a0030",
        "control-short-100s-cmu-slt-a0030",
        "control-boundary-cmu-bdl-a0001-165hz",
        "control-boundary-cmu-slt-a0001-170hz",
        "control-high-f0-cmu-bdl-a0001-220hz",
        "control-stereo-cmu-bdl-a0010",
        "control-stereo-offset-cmu-bdl-a0010",
        "control-room-mild-cmu-rms-a0010",
        "control-room-heavy-cmu-rms-a0010",
    ]
    assert set(controls.CONTROL_BUILDERS) == set(control_ids)


def test_smoke_subset_covers_each_sweep_family() -> None:
    smoke_ids = {control.control_id for control in controls.controls_for_subset("smoke")}
    covered_families = {
        sweep.sweep_id
        for sweep in controls.CONTROL_SWEEPS
        if smoke_ids & {control.control_id for control in sweep.controls}
    }

    assert {
        "mp3-bitrate",
        "sample-rate",
        "background-noise",
        "clipping",
        "short-clip",
        "pitch-boundary",
    } <= covered_families


def test_control_metadata_adds_stressor_and_warning_contract() -> None:
    control = next(
        control
        for control in controls.DERIVED_CONTROLS
        if control.control_id == "control-noise-cmu-rms-a0010"
    )

    metadata = controls.control_metadata(control)

    assert metadata["expected_warnings"] == frozenset(
        {
            "heuristic_detector",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    )
    assert metadata["stressor_family"] == "noise"
    assert metadata["stressor_sweep"] == "background-noise"
    assert metadata["stressor_severity"] == "mild"
    assert metadata["stressor_parameters"] == {"noise_sigma": 0.01}


def test_control_metadata_covers_all_controls() -> None:
    for control in controls.DERIVED_CONTROLS:
        metadata = controls.control_metadata(control)

        assert metadata["stressor_family"]
        assert metadata["stressor_sweep"]
        assert metadata["stressor_severity"] in {"mild", "moderate", "severe"}
        assert metadata["stressor_parameters"]


def test_codec_control_metadata_uses_codec_parameters() -> None:
    control = next(
        control
        for control in controls.DERIVED_CONTROLS
        if control.control_id == "control-mulaw-cmu-slt-a0001"
    )

    metadata = controls.control_metadata(control)

    assert metadata["stressor_family"] == "codec_transcode"
    assert metadata["stressor_parameters"] == {
        "codec": "pcm_mulaw",
        "container": "wav",
    }


def test_offset_stereo_metadata_uses_layout_parameters() -> None:
    control = next(
        control
        for control in controls.DERIVED_CONTROLS
        if control.control_id == "control-stereo-offset-cmu-bdl-a0010"
    )

    metadata = controls.control_metadata(control)

    assert metadata["stressor_family"] == "channel_layout"
    assert metadata["stressor_parameters"] == {"channels": 2, "delay_ms": 1.5}


def test_control_generator_regenerates_when_sidecar_is_missing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    calls: list[tuple[Path, Path]] = []
    control = controls.DerivedControl(
        control_id="control-mp3-cmu-slt-a0001",
        base_entry_id="base",
        output_name="out.wav",
        format="wav",
        description="test control",
    )
    (tmp_path / "out.wav").write_bytes(b"stale")

    monkeypatch.setattr(controls, "DERIVED_CONTROLS", (control,))
    monkeypatch.setattr(controls, "ensure_layout", lambda: None)
    monkeypatch.setattr(
        controls,
        "_load_base_audio",
        lambda base_entry_ids: {"base": tmp_path / "input.wav"},
    )
    monkeypatch.setattr(
        controls,
        "CONTROL_BUILDERS",
        {"control-mp3-cmu-slt-a0001": lambda src, dest: calls.append((src, dest))},
    )
    monkeypatch.setattr(controls, "controls_dir", lambda: tmp_path)

    controls.generate_controls()

    assert calls == [(tmp_path / "input.wav", tmp_path / "out.wav")]
    assert controls._control_sidecar_path(control).exists()


def test_controls_main_exits_cleanly_for_missing_ffmpeg(monkeypatch) -> None:
    monkeypatch.setattr(
        controls,
        "_parse_args",
        lambda: SimpleNamespace(force=False),
    )
    monkeypatch.setattr(
        controls,
        "generate_controls",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            FileNotFoundError("ffmpeg is required"),
        ),
    )

    with pytest.raises(SystemExit, match="ffmpeg is required"):
        controls.main()


def test_controls_main_exits_cleanly_for_unknown_control(monkeypatch) -> None:
    monkeypatch.setattr(
        controls,
        "_parse_args",
        lambda: SimpleNamespace(force=False),
    )
    monkeypatch.setattr(
        controls,
        "generate_controls",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("Unknown control: bad")),
    )

    with pytest.raises(SystemExit, match="Unknown control: bad"):
        controls.main()


def test_controls_main_exits_cleanly_for_ffmpeg_runtime_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        controls,
        "_parse_args",
        lambda: SimpleNamespace(force=False),
    )
    monkeypatch.setattr(
        controls,
        "generate_controls",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("ffmpeg mp3 transcode failed"),
        ),
    )

    with pytest.raises(SystemExit, match="ffmpeg mp3 transcode failed"):
        controls.main()
