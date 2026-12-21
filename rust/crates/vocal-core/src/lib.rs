//! Live voice estimators for the server's live sessions and the browser's live worker.
//!
//! Every floating-point operation runs in a fixed order with no fused multiply-add, and
//! every transcendental function comes from the `libm` crate, so arm64, x86_64 and
//! wasm32 builds compute the same bits. Agreement with the reference packets is to rounding:
//! NumPy delegates dot products to BLAS and transcendental functions to the platform, so
//! its last bits vary by platform.

// `unsafe` belongs to the binding crates, at the Python and WebAssembly boundaries.
#![forbid(unsafe_code)]

pub mod analyzer;
pub mod burg;
pub mod config;
pub mod cpps;
pub mod exercise_config;
pub mod exercise_library;
mod exercise_parsing;
mod exercise_plan;
pub mod exercise_scoring;
pub mod exercise_targets;
mod exercise_texts;
pub mod fft;
pub mod formant_peaks;
pub mod goal_profiles;
pub mod harmonics;
pub mod hnr;
pub mod intensity;
pub mod json;
pub mod levels;
pub mod ltas;
pub mod memo;
pub mod mp3;
pub mod numeric;
pub mod packet;
pub mod perturbation;
pub mod pitch;
pub mod presentation;
pub mod prob_pitch;
pub mod prob_pitch_stream;
pub mod quality;
pub mod resampling;
pub mod resonance;
pub mod resonance_scale;
pub mod resonance_scale_batch;
pub mod resonance_scale_stream;
pub mod resonance_snapshot;
pub mod resonance_snapshot_stream;
pub mod ring_buffer;
pub mod rolling_stats;
pub mod roots;
pub mod rounding;
pub mod saved;
pub mod saved_stage2;
pub mod segments;
pub mod session;
pub mod sibilant_batch;
pub mod sibilant_frames;
pub mod sibilants;
pub mod transport;
pub mod voicing_gate;

/// An argument the estimators reject, with its `ValueError` message.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InvalidArgument(pub &'static str);
