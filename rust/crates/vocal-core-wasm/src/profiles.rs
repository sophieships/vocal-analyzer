//! A synchronous request and response share one buffer per WebAssembly instance.

use std::sync::{Mutex, MutexGuard, PoisonError};

use vocal_core::exercise_library::exercise_library_json;
use vocal_core::exercise_targets::exercise_target_profile_json;
use vocal_core::goal_profiles::goal_profile_json;
use vocal_core::json::WireError;

use crate::fail;

fn buffer() -> MutexGuard<'static, Vec<u8>> {
    static BUFFER: Mutex<Vec<u8>> = Mutex::new(Vec::new());
    BUFFER.lock().unwrap_or_else(PoisonError::into_inner)
}

#[unsafe(no_mangle)]
pub extern "C" fn profile_input(len: usize) -> *mut u8 {
    let mut input = buffer();
    input.clear();
    if input.try_reserve_exact(len).is_err() {
        return fail("Could not allocate the profile request");
    }
    input.resize(len, 0);
    input.as_mut_ptr()
}

/// Result bytes until the next `profile_input` or `profile_free`, or null with the message in last_error_ptr.
#[unsafe(no_mangle)]
pub extern "C" fn goal_profile_run() -> *const u8 {
    run(goal_profile_json)
}

#[unsafe(no_mangle)]
pub extern "C" fn exercise_target_profile_run() -> *const u8 {
    run(exercise_target_profile_json)
}

#[unsafe(no_mangle)]
pub extern "C" fn exercise_library_run() -> *const u8 {
    run(exercise_library_json)
}

#[unsafe(no_mangle)]
pub extern "C" fn presentation_run() -> *const u8 {
    run(vocal_core::presentation::presentation_json)
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_stage2_run(recording: &crate::acoustics::Recording) -> *const u8 {
    run(|request| vocal_core::saved_stage2::saved_stage2_json(request, &recording.samples))
}

fn run(operation: impl FnOnce(&str) -> Result<String, WireError>) -> *const u8 {
    // A WebAssembly trap cannot unwind a held lock before the host calls profile_free.
    let request = std::mem::take(&mut *buffer());
    let input = std::str::from_utf8(&request).map_err(|error| WireError(error.to_string()));
    match input.and_then(operation) {
        Ok(json) => {
            let mut bytes = buffer();
            *bytes = json.into_bytes();
            bytes.as_ptr()
        }
        Err(error) => fail(error.0),
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn profile_len() -> usize {
    buffer().len()
}

#[unsafe(no_mangle)]
pub extern "C" fn profile_free() {
    *buffer() = Vec::new();
    *crate::LAST_ERROR
        .lock()
        .unwrap_or_else(PoisonError::into_inner) = String::new();
}
