from __future__ import annotations

from pathlib import Path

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

