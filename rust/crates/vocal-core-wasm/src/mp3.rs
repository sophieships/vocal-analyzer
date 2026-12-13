//! One compressed recording and its decoded mono samples, owned by the caller.

#[derive(Debug)]
pub struct Mp3 {
    bytes: Vec<u8>,
    samples: Vec<f32>,
    rate: u32,
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_new(length: usize) -> *mut Mp3 {
    let mut bytes = Vec::new();
    if bytes.try_reserve_exact(length).is_err() {
        return core::ptr::null_mut();
    }
    bytes.resize(length, 0);
    Box::into_raw(Box::new(Mp3 {
        bytes,
        samples: Vec::new(),
        rate: 0,
    }))
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_input(mp3: &mut Mp3) -> *mut u8 {
    mp3.bytes.as_mut_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_decode(mp3: &mut Mp3) -> usize {
    // Bound expansion even for free-format streams that have no duration estimate.
    let (samples, rate) = match vocal_core::mp3::decode(&mp3.bytes, 2_usize.pow(28)) {
        Ok(decoded) => decoded,
        Err(vocal_core::mp3::INVALID) => return 0,
        Err(_) => return usize::MAX,
    };
    mp3.samples = samples;
    mp3.rate = rate;
    mp3.samples.len()
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_output(mp3: &Mp3) -> *const f32 {
    mp3.samples.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_rate(mp3: &Mp3) -> u32 {
    mp3.rate
}

/// # Safety
/// A non-null pointer must be a live handle from [`mp3_new`] with no further uses.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn mp3_free(mp3: *mut Mp3) {
    if !mp3.is_null() {
        // SAFETY: decodeMp3 returns the mp3_new Box once in finally, after
        // copying decoded samples or abandoning the handle on error.
        drop(unsafe { Box::from_raw(mp3) });
    }
}
