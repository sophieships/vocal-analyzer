//! Each batch owns its input buffers and output (NaN for unavailable values).
//! The host copies the result before freeing the handle.

use std::ptr;
use vocal_core::{harmonics, perturbation, prob_pitch, sibilant_batch};

#[derive(Debug, Default)]
pub struct Batch {
    inputs: [Vec<f64>; 4],
    output: [f64; 16],
}

#[unsafe(no_mangle)]
pub extern "C" fn batch_new() -> *mut Batch {
    // Box::try_new is unstable. Reserve one element so even handle allocation can fail.
    let mut storage = Vec::new();
    if storage.try_reserve_exact(1).is_err() {
        return ptr::null_mut();
    }
    storage.push(Batch::default());
    Box::into_raw(storage.into_boxed_slice()).cast()
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`] and must not be used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_free(handle: *mut Batch) {
    // The one-element boxed slice has the layout of a single Batch.
    drop(unsafe { Box::from_raw(handle) });
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_input(handle: *mut Batch, slot: usize, len: usize) -> *mut f64 {
    let batch = unsafe { &mut *handle };
    let Some(buffer) = batch.inputs.get_mut(slot) else {
        return ptr::null_mut();
    };
    buffer.clear();
    if buffer.try_reserve_exact(len).is_err() {
        return ptr::null_mut();
    }
    buffer.resize(len, 0.0);
    buffer.as_mut_ptr()
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_perturbation(
    handle: *mut Batch,
    rate: f64,
    first_s: f64,
    hop_s: f64,
) -> *const f64 {
    let b = unsafe { &mut *handle };
    let [pcm, f0, ..] = &b.inputs;
    let p = perturbation::perturbation(pcm, rate, f0, first_s, hop_s);
    b.output[0] = p.jitter_local_percent.unwrap_or(f64::NAN);
    b.output[1] = p.shimmer_local_percent.unwrap_or(f64::NAN);
    b.output.as_ptr()
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_harmonics(handle: *mut Batch, rate: f64, f0: f64) -> *const f64 {
    let b = unsafe { &mut *handle };
    let [pcm, formants, bandwidths, _] = &b.inputs;
    let h = harmonics::harmonics(pcm, rate, f0, formants, bandwidths);
    b.output[0] = h.raw_h1_h2_db.unwrap_or(f64::NAN);
    b.output[1] = h.corrected_h1_h2_db.unwrap_or(f64::NAN);
    b.output[2] = h.h1_a3_db.unwrap_or(f64::NAN);
    b.output[3] = f64::from(h.raw_h1_h2_suppressed_at_high_f0);
    b.output.as_ptr()
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_sibilants(handle: *mut Batch, rate: f64) -> *const f64 {
    let b = unsafe { &mut *handle };
    let [pcm, voiced, source, windows] = &b.inputs;
    let bands = sibilant_batch::sibilant_batch(pcm, voiced, source, rate, windows);
    for (out, band) in b.output.as_chunks_mut::<8>().0.iter_mut().zip(bands) {
        *out = band.map_or([f64::NAN; 8], |band| {
            let m = band.moments;
            [
                m.center_of_gravity_hz,
                m.spread_hz,
                m.skewness,
                m.kurtosis,
                band.peak_freq_hz,
                band.frame_count as f64,
                m.segment_count as f64,
                m.total_duration_s,
            ]
        });
    }
    b.output.as_ptr()
}

/// Return interleaved frame centers and F0, with zero for unvoiced frames.
/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_pitch(
    handle: *mut Batch,
    rate: u32,
    pitch_floor_hz: f64,
    pitch_ceiling_hz: f64,
    hop_s: f64,
    window_s: f64,
) -> *const f64 {
    let b = unsafe { &mut *handle };
    let config = prob_pitch::ProbPitchConfig {
        pitch_floor_hz,
        pitch_ceiling_hz,
        hop_s,
        window_s,
        ..Default::default()
    };
    let pcm = std::mem::take(&mut b.inputs[0]);
    let Ok(frames) = prob_pitch::track_pitch_viterbi(pcm, rate, &config) else {
        return ptr::null();
    };
    b.inputs[0] = frames
        .into_iter()
        .flat_map(|f| [f.time_s, f.f0_hz.unwrap_or(0.0)])
        .collect();
    b.inputs[0].as_ptr()
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`] after [`batch_pitch`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_pitch_len(handle: *const Batch) -> usize {
    unsafe { &*handle }.inputs[0].len()
}

macro_rules! measurements {
    ($($name:ident),*) => {$(
        #[unsafe(export_name = concat!("saved_", stringify!($name)))]
        pub extern "C" fn $name(b: &mut Batch) -> *const f64 {
            let [x, y, args, _] = &b.inputs;
            let Ok(out) = vocal_core::saved::measure(stringify!($name), x, y, args) else {
                return ptr::null();
            };
            b.inputs[0] = out;
            b.inputs[0].as_ptr()
        }
    )*}
}
measurements!(pitch_summary, clipping, levels);
measurements!(score, ceilings, corridor, medians, dispersion, vtl);
measurements!(nuclei, stable, merge, classify, aggregate);
