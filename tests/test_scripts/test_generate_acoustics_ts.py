from __future__ import annotations

from pathlib import Path

import pytest

from scripts import generate_acoustics_ts
from scripts.generate_acoustics_ts import main, render


def test_the_module_declares_the_speed_of_sound_from_python() -> None:
    assert "export const VTL_SPEED_OF_SOUND_CM_S = 35000;\n" in render()


def test_a_fractional_constant_keeps_its_fraction(monkeypatch) -> None:
    monkeypatch.setattr(generate_acoustics_ts.acoustics, "VTL_SPEED_OF_SOUND_CM_S", 34300.5)

    assert "export const VTL_SPEED_OF_SOUND_CM_S = 34300.5;\n" in render()


@pytest.mark.parametrize("edit", ["= 35000;", "= 35001;"])
def test_check_fails_on_a_hand_edit_and_passes_on_the_generated_module(
    tmp_path: Path, monkeypatch, edit: str
) -> None:
    output = tmp_path / "acoustics.generated.ts"
    monkeypatch.setattr(generate_acoustics_ts, "OUTPUT", output)
    assert main([]) == 0
    output.write_text(output.read_text().replace("= 35000;", edit))

    assert main(["--check"]) == (0 if edit == "= 35000;" else 1)
    assert edit in output.read_text()


def test_check_fails_when_the_module_is_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(generate_acoustics_ts, "OUTPUT", tmp_path / "acoustics.generated.ts")

    assert main(["--check"]) == 1
