//! A synchronous request and response share one buffer per WebAssembly instance.

use std::sync::{Mutex, MutexGuard, PoisonError};

use vocal_core::goal_profiles::goal_profile_json;
use vocal_core::json::WireError;

use crate::fail;

fn buffer() -> MutexGuard<'static, Vec<u8>> {
    static BUFFER: Mutex<Vec<u8>> = Mutex::new(Vec::new());
    BUFFER.lock().unwrap_or_else(PoisonError::into_inner)
}

#[unsafe(no_mangle)]
pub extern "C" fn goal_profile_input(len: usize) -> *mut u8 {
    let mut input = buffer();
    input.resize(len, 0);
    input.as_mut_ptr()
}

/// Result bytes until the next request, or null with the message in last_error_ptr.
#[unsafe(no_mangle)]
pub extern "C" fn goal_profile_run() -> *const u8 {
    let mut bytes = buffer();
    let request = std::str::from_utf8(&bytes).map_err(|error| WireError(error.to_string()));
    match request.and_then(goal_profile_json) {
        Ok(json) => {
            *bytes = json.into_bytes();
            bytes.as_ptr()
        }
        Err(error) => fail(error.0),
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn goal_profile_len() -> usize {
    buffer().len()
}
