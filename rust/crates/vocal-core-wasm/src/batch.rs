//! Each batch owns its input buffers and output (NaN for unavailable values).
//! The host copies the result before freeing the handle.

use std::ptr;
use vocal_core::{perturbation, prob_pitch, sibilant_batch};

#[derive(Debug, Default)]
pub struct Batch {
    inputs: [Vec<f64>; 4],
    detector: sibilant_batch::Detector,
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
    // SAFETY: batch_new boxed exactly one Batch, with its size and alignment.
    // The host returns that allocation once in finally, after all buffer access.
    drop(unsafe { Box::from_raw(handle) });
}

/// # Safety
/// `handle` is a live pointer from [`batch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_input(handle: *mut Batch, slot: usize, len: usize) -> *mut f64 {
    // SAFETY: The host owns this live batch exclusively and finishes each
    // slot's len-element write before requesting another buffer.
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
    // SAFETY: PCM and F0 writes are complete. The host grants sole access
    // to this batch until it copies the first two output doubles.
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
pub unsafe extern "C" fn batch_sibilants(
    handle: *mut Batch,
    rate: f64,
    offset: usize,
    end: usize,
) -> *const f64 {
    // SAFETY: The host has finished writing this block and holds the live
    // batch exclusively across blocks. Only the final 16 doubles are copied.
    let b = unsafe { &mut *handle };
    let bands = b
        .detector
        .block(b.inputs.each_ref().map(Vec::as_slice), rate, offset, end);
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
    // SAFETY: The host finished the PCM write and retains no view of slot
    // zero, so the live batch may consume its Vec and replace it with frames.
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
/// `handle` is a live pointer from [`batch_new`] after [`batch_pitch`] or a saved measurement.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn batch_pitch_len(handle: *const Batch) -> usize {
    // SAFETY: The host reads the same live batch after the result replaces
    // slot zero and before copying this many f64 values and freeing it.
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
measurements!(pitch_summary, quartiles, clipping, levels);
measurements!(score, ceilings, corridor, medians, dispersion, vtl);
measurements!(nuclei, stable, merge, classify, aggregate);
