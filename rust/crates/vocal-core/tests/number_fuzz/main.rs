//! Property tests that feed the core sound nobody expects: silence, single samples,
//! non-finite and extreme values, constant offsets, tones at every limit, odd rates and
//! buffers split at every possible place.
//!
//! Four promises hold for every input. The core returns, within bounded memory, without a
//! panic. It never emits a non-finite number as a measurement. Sound that is not a voice
//! gets no confident reading. The same samples give the same answer however they are cut.

mod case_file;
mod live;
mod not_a_voice;
mod saved;
mod signals;
mod stream;
mod wasm_cases;
