"""An independent second-order resonator response for checking formant corrections."""

import numpy as np


def reference_resonator_db(harmonic, formant, bandwidth, sample_rate):
    """Independent digital-filter frequency response, normalized at DC."""
    pole = np.exp((-np.pi * bandwidth + 2j * np.pi * formant) / sample_rate)
    denominator = np.poly([pole, pole.conjugate()]).real
    z_inverse = np.exp(-2j * np.pi * harmonic / sample_rate)
    response = sum(denominator) / np.polynomial.polynomial.polyval(z_inverse, denominator)
    return float(20 * np.log10(abs(response)))
