//! WebAssembly C ABI for `vocal_core::prob_pitch_stream::FixedLagPitchSmoother`.

use vocal_core::prob_pitch::ProbPitchConfig;
use vocal_core::prob_pitch_stream::{FixedLagPitchSmoother, frames_to_json};

use crate::fail;

/// A streaming fixed-lag probabilistic pitch smoother with PCM input and JSON output buffers.
#[derive(Debug)]
pub struct ProbPitch {
    inner: FixedLagPitchSmoother,
    pcm: Vec<f64>,
    output: String,
}

/// Create a fixed-lag probabilistic pitch smoother for `sample_rate_hz` and `lag_frames`,
/// or null with the error in [`crate::last_error_ptr`].
#[unsafe(no_mangle)]
pub extern "C" fn prob_pitch_new(sample_rate_hz: u32, lag_frames: usize) -> *mut ProbPitch {
    match FixedLagPitchSmoother::new(sample_rate_hz, ProbPitchConfig::default(), lag_frames) {
        Ok(inner) => Box::into_raw(Box::new(ProbPitch {
            inner,
            pcm: Vec::new(),
            output: String::new(),
        })),
        Err(error) => fail(error.0),
    }
}

/// Free a probabilistic pitch smoother.
///
/// # Safety
/// `smoother` came from [`prob_pitch_new`] and is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_free(smoother: *mut ProbPitch) {
    // SAFETY: WasmProbPitchSmoother returns the original prob_pitch_new
    // Box once after any pending output was copied, then clears its handle.
    drop(unsafe { Box::from_raw(smoother) });
}

/// Reserve `len` float64 samples for the next [`prob_pitch_push`] call.
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_pcm_input(smoother: *mut ProbPitch, len: usize) -> *mut f64 {
    // SAFETY: pushSamples has sole access to its live smoother while
    // reserving len aligned f64 slots. No earlier view is reused.
    let instance = unsafe { &mut *smoother };
    instance.pcm.clear();
    instance.pcm.resize(len, 0.0);
    instance.pcm.as_mut_ptr()
}

/// Process samples in [`prob_pitch_pcm_input`]. Returns 0 with JSON array in output, or 1 on error.
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_push(smoother: *mut ProbPitch) -> u32 {
    // SAFETY: pushSamples has finished the PCM copy. The live smoother
    // is borrowed exclusively until it returns frames or an error.
    let instance = unsafe { &mut *smoother };
    let result = instance
        .inner
        .push_samples(&instance.pcm)
        .and_then(|frames| frames_to_json(&frames))
        .map_err(|err| err.0.to_owned());
    let status = u32::from(result.is_err());
    instance.output = result.unwrap_or_else(|msg| msg);
    status
}

/// Flush remaining buffered frames at end-of-stream. Returns 0 with JSON array, or 1 on error.
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_flush(smoother: *mut ProbPitch) -> u32 {
    // SAFETY: flush runs synchronously on the live smoother between pushes,
    // after the previous result was copied out of the output buffer.
    let instance = unsafe { &mut *smoother };
    let frames = instance.inner.flush();
    let result = frames_to_json(&frames).map_err(|err| err.0.to_owned());
    let status = u32::from(result.is_err());
    instance.output = result.unwrap_or_else(|msg| msg);
    status
}

/// Reset streaming state while retaining the precomputed grid.
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_reset(smoother: *mut ProbPitch) {
    // SAFETY: The host owns the live Box exclusively between calls. Reset
    // mutates the inner stream without transferring ownership of the Box.
    unsafe { &mut *smoother }.inner.reset();
}

/// UTF-8 bytes of the last [`prob_pitch_push`] or [`prob_pitch_flush`] output.
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_output_ptr(smoother: *const ProbPitch) -> *const u8 {
    // SAFETY: push or flush has returned. Its result or error is held in
    // the live smoother while the host decodes the bytes.
    unsafe { &*smoother }.output.as_ptr()
}

/// Byte length of [`prob_pitch_output_ptr`].
///
/// # Safety
/// `smoother` is a live pointer from [`prob_pitch_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn prob_pitch_output_len(smoother: *const ProbPitch) -> usize {
    // SAFETY: The host reads the byte count from the same live smoother
    // before another push or flush can replace the returned string.
    unsafe { &*smoother }.output.len()
}
