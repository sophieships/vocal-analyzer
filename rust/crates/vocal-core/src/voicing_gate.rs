//! The adaptive voicing gate: the level a live frame must clear to read as voiced.
//!
//! The gate keeps a history of the room's level over `NOISE_FLOOR_WINDOW_S` and sets its
//! threshold from it with the three constants that follow. It reads three fields of a
//! `RealtimeConfig`, which `VoicingGateConfig` carries.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::rounding::round_to_int;

pub const NOISE_FLOOR_WINDOW_S: f64 = 10.0;
pub const NOISE_FLOOR_MARGIN_DB: f64 = 10.0;
pub const ADAPTIVE_GATE_CEILING_DBFS: f64 = -30.0;
pub const NOISE_FLOOR_MIN_RMS: f64 = 1e-5;

/// The `RealtimeConfig` fields the gate reads.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct VoicingGateConfig {
    pub min_level_dbfs: f64,
    pub packet_duration_s: f64,
    pub sample_rate_hz: u32,
}

/// The voicing level gate for one live take, as linear RMS.
#[derive(Debug, Clone)]
pub struct VoicingGate {
    absolute_min_rms: f64,
    room_rms: VecDeque<f64>,
    capacity: usize,
    seed_samples: i64,
}

/// Python's `10.0 ** (decibels / 20.0)`.
fn decibels_to_amplitude(decibels: f64) -> f64 {
    libm::pow(10.0, decibels / 20.0)
}

impl VoicingGate {
    /// # Errors
    /// Rejects durations that yield non-finite or unrepresentable history
    /// lengths or seed sample counts.
    pub fn new(config: VoicingGateConfig, seed_duration_s: f64) -> Result<Self, InvalidArgument> {
        let floor = decibels_to_amplitude(config.min_level_dbfs);
        let capacity = round_to_int(NOISE_FLOOR_WINDOW_S / config.packet_duration_s)?.max(1);
        let seed_samples = round_to_int(seed_duration_s * f64::from(config.sample_rate_hz))?;
        Ok(Self {
            absolute_min_rms: if floor > 1e-4 { floor } else { 1e-4 },
            room_rms: VecDeque::new(),
            capacity: usize::try_from(capacity)
                .map_err(|_| InvalidArgument("room history exceeds buffer capacity"))?,
            seed_samples,
        })
    }

    /// Record one packet once its voicing is decided: it joins the room history when it
    /// read unvoiced or ends inside the take-start seed, unless it is digital silence.
    pub fn observe(&mut self, rms: f64, voiced: bool, end_sample: u64) {
        let in_seed = i128::from(end_sample) <= i128::from(self.seed_samples);
        if (!voiced || in_seed) && rms > NOISE_FLOOR_MIN_RMS {
            if self.room_rms.len() == self.capacity {
                self.room_rms.pop_front();
            }
            self.room_rms.push_back(rms);
        }
    }

    pub(crate) fn needs_seed(&self) -> bool {
        self.room_rms.is_empty()
    }

    /// The linear RMS a frame must clear to read as voiced.
    pub fn min_voiced_rms(&self) -> f64 {
        let mut room = self.room_rms.iter();
        let Some(&first) = room.next() else {
            return self.absolute_min_rms;
        };
        // Python's min() keeps the first of equal values.
        let quietest = room.fold(first, |low, &value| if value < low { value } else { low });
        let margin = decibels_to_amplitude(NOISE_FLOOR_MARGIN_DB);
        let ceiling = decibels_to_amplitude(ADAPTIVE_GATE_CEILING_DBFS);
        let scaled = quietest * margin;
        let adaptive = if ceiling < scaled { ceiling } else { scaled };
        if adaptive > self.absolute_min_rms {
            adaptive
        } else {
            self.absolute_min_rms
        }
    }
}
