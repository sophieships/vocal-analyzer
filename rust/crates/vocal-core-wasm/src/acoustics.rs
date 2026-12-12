//! Mono f64 PCM in (8 bytes/sample; WASM linear memory stays grown after free,
//! so long recordings should run in a disposable module instance), optional
//! scalars (NaN if absent) and array data out.
//! Each result remains valid until the next call on this recording.

use vocal_core::{hnr, intensity, ltas};

#[derive(Debug)]
pub struct Recording {
    pub(crate) samples: Vec<f64>,
    output: Vec<f64>,
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_new(length: usize) -> Box<Recording> {
    Box::new(Recording {
        samples: vec![0.0; length],
        output: Vec::new(),
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_free(recording: Box<Recording>) {
    drop(recording);
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_input(recording: &mut Recording) -> *mut f64 {
    recording.samples.as_mut_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_output(recording: &Recording) -> *const f64 {
    recording.output.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_hnr(recording: &Recording, rate: u32, floor_hz: f64) -> f64 {
    hnr::hnr_db(&recording.samples, rate, floor_hz).unwrap_or(f64::NAN)
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_intensity(
    recording: &mut Recording,
    rate: u32,
    floor_hz: f64,
) -> usize {
    let result = intensity::intensity(&recording.samples, rate, floor_hz);
    recording.output = vec![
        result.mean_db.unwrap_or(f64::NAN),
        result.first_time_s,
        result.step_s,
    ];
    recording.output.extend(result.values_db);
    recording.output.len()
}

#[unsafe(no_mangle)]
pub extern "C" fn recording_ltas(recording: &mut Recording, rate: u32) -> usize {
    let Some(result) = ltas::ltas(&recording.samples, rate) else {
        return 0;
    };
    recording.output = vec![
        result.alpha_ratio_db.unwrap_or(f64::NAN),
        result.hammarberg_index_db.unwrap_or(f64::NAN),
        result.spectral_slope_db_per_oct.unwrap_or(f64::NAN),
    ];
    recording.output.extend(result.band_power);
    recording.output.len()
}
