//! Suppress sub-pitch rumble before it can mask the first autocorrelation zero.

#[derive(Debug, Clone)]
pub(crate) struct HighPass([Biquad; 2]);

impl HighPass {
    pub(crate) fn new(rate: u32) -> Self {
        // Bilinear transform of a fourth-order Butterworth high-pass, prewarped at 55 Hz.
        let k = libm::tan(core::f64::consts::PI * 55.0 / f64::from(rate));
        let root = core::f64::consts::SQRT_2;
        Self([
            Biquad::new(k, (2.0 + root).sqrt()),
            Biquad::new(k, (2.0 - root).sqrt()),
        ])
    }

    pub(crate) fn filter(&mut self, sample: f64) -> f64 {
        let y = self.0[0].filter(sample);
        self.0[1].filter(y)
    }
}

#[derive(Debug, Clone)]
struct Biquad {
    gain: f64,
    a1: f64,
    a2: f64,
    z1: f64,
    z2: f64,
}

impl Biquad {
    fn new(k: f64, inverse_q: f64) -> Self {
        let damping = inverse_q * k;
        let gain = 1.0 / (1.0 + damping + k * k);
        Self {
            gain,
            a1: 2.0 * (k * k - 1.0) * gain,
            a2: (1.0 - damping + k * k) * gain,
            z1: 0.0,
            z2: 0.0,
        }
    }

    fn filter(&mut self, sample: f64) -> f64 {
        let x = self.gain * sample;
        let y = x + self.z1;
        self.z1 = self.z2 - 2.0 * x - self.a1 * y;
        self.z2 = x - self.a2 * y;
        y
    }
}
