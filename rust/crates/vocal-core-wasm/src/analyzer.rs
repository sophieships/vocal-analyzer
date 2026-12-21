//! The live analyzer (`vocal_core::session`), as the browser's live worker drives it.
//!
//! The caller writes the configuration JSON into [`analyzer_config_input`] and calls
//! [`analyzer_new`]; then, for each PCM frame, writes the frame into
//! [`analyzer_pcm_input`] and its metadata JSON into [`analyzer_meta_input`] and calls
//! [`analyzer_accept_pcm_json`]. Its result, the packets' JSON or the error message, is
//! readable at [`analyzer_output_ptr`] until the next call on the session.

use std::sync::{Mutex, PoisonError};

use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::session::accept_pcm_json;

use crate::fail;

#[link(wasm_import_module = "vocal_core")]
// SAFETY: loadVocalCore supplies a no-argument clock returning a JS number.
// It catches clock exceptions and defers reporting until the Rust call returns.
unsafe extern "C" {
    /// The host's monotonic clock in milliseconds.
    safe fn now_ms() -> f64;
}

/// The configuration JSON for the next [`analyzer_new`].
static CONFIG_INPUT: Mutex<Vec<u8>> = Mutex::new(Vec::new());

/// A live analysis session with the buffers the caller reads and writes.
#[derive(Debug)]
pub struct Analyzer {
    inner: StreamingAnalyzer,
    config: String,
    pcm: Vec<u8>,
    meta: Vec<u8>,
    output: String,
}

fn text(bytes: &[u8], name: &str) -> Result<String, String> {
    String::from_utf8(bytes.to_vec()).map_err(|_| format!("{name} is not valid UTF-8"))
}

fn resized(buffer: &mut Vec<u8>, len: usize) -> *mut u8 {
    buffer.clear();
    buffer.resize(len, 0);
    buffer.as_mut_ptr()
}

/// The buffer for the next session's configuration JSON (`len` UTF-8 bytes), valid until
/// the next call.
#[unsafe(no_mangle)]
pub extern "C" fn analyzer_config_input(len: usize) -> *mut u8 {
    resized(
        &mut CONFIG_INPUT.lock().unwrap_or_else(PoisonError::into_inner),
        len,
    )
}

/// A session for the configuration in [`analyzer_config_input`], or null with the
/// reference's `ValueError` message in [`crate::last_error_ptr`].
#[unsafe(no_mangle)]
pub extern "C" fn analyzer_new() -> *mut Analyzer {
    let input = std::mem::take(&mut *CONFIG_INPUT.lock().unwrap_or_else(PoisonError::into_inner));
    let created = text(&input, "config_json").and_then(|json| {
        let config = AnalyzerConfig::from_json(&json).map_err(|error| error.0)?;
        let normalized = config.to_wire().dump(true).map_err(|error| error.0)?;
        let inner = StreamingAnalyzer::new(config).map_err(|error| error.0.to_owned())?;
        Ok(Analyzer {
            inner,
            config: normalized,
            pcm: Vec::new(),
            meta: Vec::new(),
            output: String::new(),
        })
    });
    match created {
        Ok(analyzer) => Box::into_raw(Box::new(analyzer)),
        Err(message) => fail(message),
    }
}

/// Free a session.
///
/// # Safety
/// `analyzer` came from [`analyzer_new`] and is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_free(analyzer: *mut Analyzer) {
    // SAFETY: WasmLiveSession returns the analyzer_new Box once. Its idle
    // guard rejects release from a clock callback while Rust borrows it.
    drop(unsafe { Box::from_raw(analyzer) });
}

/// The normalized configuration, `json.dumps(RealtimeConfig.to_dict())`;
/// [`analyzer_config_len`] gives its length.
///
/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_config_ptr(analyzer: *const Analyzer) -> *const u8 {
    // SAFETY: The constructor reads this live Analyzer before any frame
    // processing. Its config String retains ownership of the UTF-8 bytes.
    unsafe { &*analyzer }.config.as_ptr()
}

/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_config_len(analyzer: *const Analyzer) -> usize {
    // SAFETY: The host requests the byte count on the same live, immutable
    // config used for analyzer_config_ptr.
    unsafe { &*analyzer }.config.len()
}

/// The buffer for the next frame's `len` bytes of interleaved little-endian float32 PCM,
/// valid until the next call.
///
/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_pcm_input(analyzer: *mut Analyzer, len: usize) -> *mut u8 {
    // SAFETY: WasmLiveSession exclusively holds the live handle for this
    // frame. The host fills only the len bytes returned by resized.
    resized(&mut unsafe { &mut *analyzer }.pcm, len)
}

/// The buffer for the next frame's metadata JSON (`len` UTF-8 bytes), valid until the
/// next call.
///
/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_meta_input(analyzer: *mut Analyzer, len: usize) -> *mut u8 {
    // SAFETY: The live session's PCM write has finished. Its guarded call
    // now has sole access to resize and fill the metadata Vec.
    resized(&mut unsafe { &mut *analyzer }.meta, len)
}

/// `accept_pcm_json` on the frame and metadata in the input buffers. Returns 0 with the
/// packets' JSON array in the output, or 1 with the reference's error message there.
///
/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_accept_pcm_json(analyzer: *mut Analyzer) -> u32 {
    // SAFETY: Both writes are complete. WasmLiveSession rejects reentry and
    // free on this handle even when now_ms calls back into the host.
    let analyzer = unsafe { &mut *analyzer };
    let result = text(&analyzer.meta, "meta_json").and_then(|meta| {
        accept_pcm_json(&mut analyzer.inner, &analyzer.pcm, &meta, &mut || now_ms())
            .map_err(|error| error.0)
    });
    let status = u32::from(result.is_err());
    analyzer.output = result.unwrap_or_else(|message| message);
    status
}

/// The UTF-8 bytes of the last [`analyzer_accept_pcm_json`] result;
/// [`analyzer_output_len`] gives their length.
///
/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_output_ptr(analyzer: *const Analyzer) -> *const u8 {
    // SAFETY: The exclusive frame borrow has ended. The live session owns
    // both successful packets and error text until the host copies them.
    unsafe { &*analyzer }.output.as_ptr()
}

/// # Safety
/// `analyzer` is a live pointer from [`analyzer_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn analyzer_output_len(analyzer: *const Analyzer) -> usize {
    // SAFETY: The host reads the length on the same live handle before
    // another frame can replace the String behind analyzer_output_ptr.
    unsafe { &*analyzer }.output.len()
}
