"""Plane-wave vocal tract: transfer function and resonances from an area function.

The tract is a chain of cylindrical sections from glottis to lips. Each section is a
lossy transmission line (Sondhi and Schroeter 1987, "A hybrid time-frequency domain
articulatory speech synthesizer", IEEE Trans. ASSP 35(7)) and the lips radiate through
a piston-in-baffle load (Flanagan 1972, parallel resistance and inertance). The
source is an ideal volume-velocity source at the glottis, shunted by the impedance of
a glottal opening of constant area when one is given (kinetic resistance at a fixed
subglottal pressure plus the inertance of the slit), which widens the low resonances
as a leaky glottis does. The transfer function is lip volume velocity over source
volume velocity, and its poles are the true resonances of the render, whatever the
fundamental frequency.

Units are CGS: cm, cm², g, s.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SOUND_SPEED_CM_S = 35_000.0
AIR_DENSITY_G_CM3 = 1.14e-3
SUBGLOTTAL_PRESSURE_DYN_CM2 = 8_000.0
GLOTTAL_THICKNESS_CM = 0.3


@dataclass(frozen=True)
class Losses:
    """Loss constants of the Sondhi-Schroeter line; all zero gives a lossless tract."""

    wall_resistance_rad_s: float = 130.0 * np.pi
    wall_stiffness_rad2_s2: float = (30.0 * np.pi) ** 2
    wall_coupling_rad2_s2: float = (406.0 * np.pi) ** 2
    viscothermal_rad_s: float = 4.0


LOSSLESS = Losses(0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Tract:
    """Section lengths and areas ordered from glottis to lips."""

    lengths_cm: tuple[float, ...]
    areas_cm2: tuple[float, ...]
    losses: Losses = Losses()
    radiates: bool = True
    glottal_area_cm2: float = 0.0

    def __post_init__(self) -> None:
        if len(self.lengths_cm) != len(self.areas_cm2) or not self.lengths_cm:
            raise ValueError("lengths and areas must be non-empty and of equal size")
        if min(self.lengths_cm) <= 0.0 or min(self.areas_cm2) <= 0.0:
            raise ValueError("section lengths and areas must be positive")

    @property
    def length_cm(self) -> float:
        return float(sum(self.lengths_cm))

    def scaled(self, factor: float) -> Tract:
        """The same shape with every section length multiplied by ``factor``."""
        return Tract(
            tuple(length * factor for length in self.lengths_cm),
            self.areas_cm2,
            self.losses,
            self.radiates,
            self.glottal_area_cm2,
        )


@dataclass(frozen=True)
class Resonance:
    """One pole of the transfer function."""

    frequency_hz: float
    bandwidth_hz: float


def _denominator(tract: Tract, s: np.ndarray) -> np.ndarray:
    """Glottal over lip volume velocity at complex frequency ``s`` (rad/s)."""
    loss = tract.losses
    alpha = np.sqrt(s * loss.viscothermal_rad_s)
    wall = (s + loss.wall_resistance_rad_s) * s + loss.wall_stiffness_rad2_s2
    beta = s * loss.wall_coupling_rad2_s2 / wall + alpha
    gamma = np.sqrt((loss.wall_resistance_rad_s + s) / (beta + s))
    sigma = gamma * (beta + s)
    # [P_in, U_in] = M [P_out, U_out]; accumulate from the glottis section outward.
    m11 = np.ones_like(s)
    m12 = np.zeros_like(s)
    m21 = np.zeros_like(s)
    m22 = np.ones_like(s)
    for length, area in zip(tract.lengths_cm, tract.areas_cm2, strict=True):
        argument = sigma * (length / SOUND_SPEED_CM_S)
        cosh = np.cosh(argument)
        sinh = np.sinh(argument)
        impedance = AIR_DENSITY_G_CM3 * SOUND_SPEED_CM_S / area
        b = impedance * gamma * sinh
        c = sinh / (impedance * gamma)
        m11, m12, m21, m22 = (
            m11 * cosh + m12 * c,
            m11 * b + m12 * cosh,
            m21 * cosh + m22 * c,
            m21 * b + m22 * cosh,
        )
    radiation = np.zeros_like(s)
    if tract.radiates:
        lip_area = tract.areas_cm2[-1]
        resistance = 128.0 * AIR_DENSITY_G_CM3 * SOUND_SPEED_CM_S / (9.0 * np.pi**2 * lip_area)
        inertance = 8.0 * AIR_DENSITY_G_CM3 / (3.0 * np.pi * np.sqrt(np.pi * lip_area))
        radiation = s * inertance * resistance / (resistance + s * inertance)
    flow_ratio = m21 * radiation + m22
    if tract.glottal_area_cm2 <= 0.0:
        return flow_ratio
    velocity = np.sqrt(2.0 * SUBGLOTTAL_PRESSURE_DYN_CM2 / AIR_DENSITY_G_CM3)
    glottal = (
        AIR_DENSITY_G_CM3 * velocity / tract.glottal_area_cm2
        + s * AIR_DENSITY_G_CM3 * GLOTTAL_THICKNESS_CM / tract.glottal_area_cm2
    )
    return flow_ratio + (m11 * radiation + m12) / glottal


def transfer_function(tract: Tract, frequencies_hz: np.ndarray) -> np.ndarray:
    """Complex lip/glottis volume-velocity ratio at real frequencies."""
    s = 2j * np.pi * np.asarray(frequencies_hz, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        response = 1.0 / _denominator(tract, s.astype(complex))
    # At 0 Hz the lossy line's wall branch is singular; the tract passes DC unchanged.
    return np.where(np.asarray(frequencies_hz) == 0.0, 1.0 + 0.0j, response)


def _refine_pole(tract: Tract, start: complex) -> complex | None:
    """Newton iteration on the denominator from a starting point near the axis."""
    s = start
    for _ in range(60):
        step = 1e-4 * max(abs(s), 1.0)
        value = _denominator(tract, np.array([s]))[0]
        slope = (
            _denominator(tract, np.array([s + step]))[0]
            - _denominator(tract, np.array([s - step]))[0]
        ) / (2.0 * step)
        if slope == 0.0:
            return None
        update = value / slope
        s = s - update
        if abs(update) < 1e-9 * max(abs(s), 1.0):
            return s
    return None


def resonances(
    tract: Tract, *, max_frequency_hz: float = 8_000.0, grid_step_hz: float = 2.0
) -> tuple[Resonance, ...]:
    """Poles below ``max_frequency_hz`` in rising frequency order.

    Peaks of the magnitude response on a grid start a Newton search for the complex
    pole; the wall resonance below 300 Hz belongs to the tissue, not the air column,
    and is left out.
    """
    grid = np.arange(grid_step_hz, max_frequency_hz + grid_step_hz, grid_step_hz)
    magnitude = np.abs(transfer_function(tract, grid))
    peaks = np.flatnonzero((magnitude[1:-1] > magnitude[:-2]) & (magnitude[1:-1] >= magnitude[2:]))
    found: list[Resonance] = []
    for index in peaks + 1:
        pole = _refine_pole(tract, complex(-50.0, 2.0 * np.pi * grid[index]))
        if pole is None or pole.real > 1e-9 * abs(pole):
            continue
        frequency = pole.imag / (2.0 * np.pi)
        if not 0.0 < frequency <= max_frequency_hz:
            continue
        if any(abs(frequency - known.frequency_hz) < 1.0 for known in found):
            continue
        found.append(Resonance(float(frequency), float(-pole.real / np.pi)))
    return tuple(sorted(found, key=lambda item: item.frequency_hz))
