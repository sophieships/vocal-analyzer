from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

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
        "control-mp3-cmu-slt-a0001"
    ]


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
