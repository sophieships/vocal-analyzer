//! vocal-core for the browser, built for `wasm32-unknown-unknown`.
//!
//! The module exports a plain C ABI over its linear memory, so TypeScript instantiates it
//! with `WebAssembly.instantiate` and needs no generated glue. Each object is an opaque
//! handle (a pointer) that the caller frees. A call that allocates can grow the memory,
//! which detaches every typed-array view of it, so the caller makes its views after the
//! call that returns the pointer. `web/vocal-core/vocal-core.ts` wraps this ABI.
//!
//! The module imports one function, `vocal_core.now_ms() -> f64`: the host's monotonic
//! clock in milliseconds, which the live analyzer reads for each packet's latency. A
//! native build cannot link that import, so the analyzer exists only in WebAssembly builds.
//!
//! `live_allocation_count` and `live_allocation_bytes` count the heap allocations not yet
//! freed, for the memory tests.

mod acoustics;
mod allocations;
#[cfg(target_family = "wasm")]
mod analyzer;
mod batch;
mod mp3;
mod prob_pitch;
mod profiles;
mod saved;
mod snapshot;

use std::sync::{Mutex, PoisonError};

use vocal_core::resampling::StreamingDecimator;

/// The message of the last failed constructor call.
static LAST_ERROR: Mutex<String> = Mutex::new(String::new());

fn fail<T>(message: impl Into<String>) -> *mut T {
    *LAST_ERROR.lock().unwrap_or_else(PoisonError::into_inner) = message.into();
    std::ptr::null_mut()
}

/// The UTF-8 bytes of the last error message; [`last_error_len`] gives their length.
#[unsafe(no_mangle)]
pub extern "C" fn last_error_ptr() -> *const u8 {
    LAST_ERROR
        .lock()
        .unwrap_or_else(PoisonError::into_inner)
        .as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn last_error_len() -> usize {
    LAST_ERROR
        .lock()
        .unwrap_or_else(PoisonError::into_inner)
        .len()
}

/// A [`StreamingDecimator`] with the buffers the caller reads and writes.
#[derive(Debug)]
pub struct Decimator {
    inner: StreamingDecimator,
    input: Vec<f64>,
    output: Vec<f32>,
}

/// A new decimator, or null with the reason in [`last_error_ptr`].
#[unsafe(no_mangle)]
pub extern "C" fn decimator_new(
    source_rate_hz: u32,
    target_rate_hz: u32,
    num_taps: u32,
) -> *mut Decimator {
    match StreamingDecimator::new(source_rate_hz, target_rate_hz, num_taps as usize) {
        Ok(inner) => Box::into_raw(Box::new(Decimator {
            inner,
            input: Vec::new(),
            output: Vec::new(),
        })),
        Err(error) => fail(error.0),
    }
}

/// Free a decimator.
///
/// # Safety
/// `decimator` came from [`decimator_new`] and is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn decimator_free(decimator: *mut Decimator) {
    drop(unsafe { Box::from_raw(decimator) });
}

/// # Safety
/// `decimator` is a live pointer from [`decimator_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn decimator_output_rate_hz(decimator: *const Decimator) -> u32 {
    unsafe { &*decimator }.inner.output_rate_hz()
}

/// The buffer for the next chunk's `len` samples, valid until the next call.
///
/// # Safety
/// `decimator` is a live pointer from [`decimator_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn decimator_input(decimator: *mut Decimator, len: usize) -> *mut f64 {
    let decimator = unsafe { &mut *decimator };
    decimator.input.clear();
    decimator.input.resize(len, 0.0);
    decimator.input.as_mut_ptr()
}

/// Decimate the chunk in the input buffer; returns the output length, whose samples
/// [`decimator_output`] points to.
///
/// # Safety
/// `decimator` is a live pointer from [`decimator_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn decimator_process(decimator: *mut Decimator) -> usize {
    let decimator = unsafe { &mut *decimator };
    decimator.output = decimator.inner.process(&decimator.input);
    decimator.output.len()
}

/// # Safety
/// `decimator` is a live pointer from [`decimator_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn decimator_output(decimator: *const Decimator) -> *const f32 {
    unsafe { &*decimator }.output.as_ptr()
}

/// Single-call mono input. The host fills it synchronously before measuring.
static CPPS_INPUT: Mutex<Vec<f64>> = Mutex::new(Vec::new());

/// Reserve `len` float64 samples or return null on failure. The pointer
/// is valid until the next `cpps_input`, `extract_cpps` or `cpps_free` call.
#[unsafe(no_mangle)]
pub extern "C" fn cpps_input(len: usize) -> *mut f64 {
    let mut pcm = CPPS_INPUT.lock().unwrap_or_else(PoisonError::into_inner);
    let Some(capacity) = vocal_core::cpps::input_capacity(len) else {
        return std::ptr::null_mut();
    };
    let additional = capacity.saturating_sub(pcm.len());
    if pcm.try_reserve_exact(additional).is_err() {
        return std::ptr::null_mut();
    }
    pcm.resize(len, 0.0);
    pcm.as_mut_ptr()
}

/// Return dB, or NaN when the measurement is undefined.
#[unsafe(no_mangle)]
pub extern "C" fn extract_cpps(sample_rate_hz: u32) -> f64 {
    let pcm = std::mem::take(&mut *CPPS_INPUT.lock().unwrap_or_else(PoisonError::into_inner));
    vocal_core::cpps::extract_cpps(pcm, sample_rate_hz).unwrap_or(f64::NAN)
}

#[unsafe(no_mangle)]
pub extern "C" fn cpps_free() {
    *CPPS_INPUT.lock().unwrap_or_else(PoisonError::into_inner) = Vec::new();
}
