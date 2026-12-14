//! WebAssembly C ABI for `vocal_core::resonance_snapshot::StreamingSnapshotSession`.

use vocal_core::resonance_snapshot_stream::StreamingSnapshotSession;

use crate::fail;

/// A personal vowel snapshot session with buffers for PCM input and JSON output.
#[derive(Debug)]
pub struct Snapshot {
    inner: StreamingSnapshotSession,
    pcm: Vec<f32>,
    output: String,
}

/// Create a snapshot session for `source_rate_hz`, or null with error in [`crate::last_error_ptr`].
#[unsafe(no_mangle)]
pub extern "C" fn snapshot_new(source_rate_hz: u32) -> *mut Snapshot {
    match StreamingSnapshotSession::new(source_rate_hz) {
        Ok(inner) => Box::into_raw(Box::new(Snapshot {
            inner,
            pcm: Vec::new(),
            output: String::new(),
        })),
        Err(error) => fail(error.0),
    }
}

/// Free a snapshot session.
///
/// # Safety
/// `snapshot` came from [`snapshot_new`] and is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_free(snapshot: *mut Snapshot) {
    // SAFETY: WasmSnapshotSession returns the original snapshot_new Box
    // exactly once between calls, then clears its private handle.
    drop(unsafe { Box::from_raw(snapshot) });
}

/// Begin collecting voiced glide frames for a new personal vowel snapshot.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_start_calibration(snapshot: *mut Snapshot) {
    // SAFETY: The host starts calibration on a live session outside any
    // sample call, so the inner calibration state is exclusively borrowed.
    unsafe { &mut *snapshot }.inner.start_calibration();
}

/// Finish calibration and activate tracking. Returns 0 with summary JSON in output, or 1 with error.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_finish_calibration(snapshot: *mut Snapshot) -> u32 {
    // SAFETY: The last sample call has returned. The host grants the live
    // session exclusive access to finalize the calibration and replace output.
    let snap = unsafe { &mut *snapshot };
    let result = snap
        .inner
        .finish_calibration()
        .map_err(|error| error.code().to_owned())
        .and_then(|json| json.dump(false).map_err(|err| err.0));
    let status = u32::from(result.is_err());
    snap.output = result.unwrap_or_else(|message| message);
    status
}

/// Clear any active snapshot or in-progress calibration.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_clear(snapshot: *mut Snapshot) {
    // SAFETY: The host holds a live handle between calls. Only the inner
    // session owns the calibration being discarded.
    unsafe { &mut *snapshot }.inner.clear_snapshot();
}

/// Forget prior audio after a gap or change of take, keeping the calibration.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_reset_input(snapshot: *mut Snapshot) {
    // SAFETY: No sample call overlaps this reset. The host still owns the
    // live Box while the inner session drops its prior audio.
    unsafe { &mut *snapshot }.inner.reset_input();
}

/// Reserve `len` float32 samples for the next [`snapshot_accept_samples`] call.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_pcm_input(snapshot: *mut Snapshot, len: usize) -> *mut f32 {
    // SAFETY: acceptSamples has sole access to this live session. It writes
    // exactly len f32 samples through a fresh view after the Vec resize.
    let snap = unsafe { &mut *snapshot };
    snap.pcm.clear();
    snap.pcm.resize(len, 0.0);
    snap.pcm.as_mut_ptr()
}

/// Process PCM in [`snapshot_pcm_input`]. Returns 0 with update JSON in output, or 1 with error.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_accept_samples(snapshot: *mut Snapshot) -> u32 {
    // SAFETY: acceptSamples has finished writing the input before lending
    // this live session exclusively for processing and output replacement.
    let snap = unsafe { &mut *snapshot };
    let result = snap
        .inner
        .accept_samples(&snap.pcm)
        .map_err(|err| err.0.to_owned())
        .and_then(|json| json.dump(false).map_err(|err| err.0));
    let status = u32::from(result.is_err());
    snap.output = result.unwrap_or_else(|message| message);
    status
}

/// UTF-8 bytes of the last [`snapshot_finish_calibration`] or [`snapshot_accept_samples`] result.
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_output_ptr(snapshot: *const Snapshot) -> *const u8 {
    // SAFETY: The live snapshot owns the calibration or sample result,
    // including error text, while the host reads it after the call.
    unsafe { &*snapshot }.output.as_ptr()
}

/// Length in bytes of [`snapshot_output_ptr`].
///
/// # Safety
/// `snapshot` is a live pointer from [`snapshot_new`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_output_len(snapshot: *const Snapshot) -> usize {
    // SAFETY: The host requests the byte count on the same live snapshot
    // before another operation can replace the output String.
    unsafe { &*snapshot }.output.len()
}
