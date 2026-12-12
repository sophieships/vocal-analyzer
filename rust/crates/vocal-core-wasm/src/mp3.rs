//! One compressed recording and its decoded mono samples, owned by the caller.

#[derive(Debug)]
pub struct Mp3 {
    bytes: Vec<u8>,
    samples: Vec<f32>,
    rate: u32,
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_new(length: usize) -> Box<Mp3> {
    Box::new(Mp3 {
        bytes: vec![0; length],
        samples: Vec::new(),
        rate: 0,
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_input(mp3: &mut Mp3) -> *mut u8 {
    mp3.bytes.as_mut_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn mp3_decode(mp3: &mut Mp3) -> usize {
    // Bound expansion even for free-format streams that have no duration estimate.
    let Ok((samples, rate)) = vocal_core::mp3::decode(&mp3.bytes, 2_usize.pow(28)) else {
        return 0;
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

#[unsafe(no_mangle)]
pub extern "C" fn mp3_free(mp3: Box<Mp3>) {
    drop(mp3);
}
