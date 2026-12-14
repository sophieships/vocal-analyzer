//! Each synchronous analysis owns its input block and output until saved_free.
use vocal_core::saved::{Preprocess, formants::Score, preprocess_saved_audio};
use vocal_core::{InvalidArgument, burg, resonance_scale_batch as scale};

#[derive(Debug)]
enum Job {
    Burg(burg::Plan, Vec<burg::Frame>),
    Scale(scale::Plan),
    Audio(Preprocess),
    Score(Box<Score>),
}

#[derive(Debug, Default)]
pub struct Saved {
    input: Vec<f64>,
    job: Option<Job>,
    message: &'static str,
}

impl Saved {
    fn check(&mut self, result: Result<(), InvalidArgument>) -> bool {
        if let Err(error) = result {
            self.message = error.0;
            return false;
        }
        true
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_new() -> *mut Saved {
    Box::into_raw(Box::default())
}

/// # Safety
/// The pointer came from saved_new and is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn saved_free(handle: *mut Saved) {
    // SAFETY: The host's finally block returns the original saved_new Box
    // once, after copying the result or consuming the error message.
    drop(unsafe { Box::from_raw(handle) });
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_input(s: &mut Saved, len: usize) -> *mut f64 {
    s.input.clear();
    if s.input.try_reserve_exact(len).is_err() {
        return std::ptr::null_mut();
    }
    s.input.resize(len, 0.0);
    s.input.as_mut_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_message(s: &Saved) -> *const u8 {
    s.message.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_message_len(s: &Saved) -> usize {
    s.message.len()
}

#[unsafe(no_mangle)]
pub extern "C" fn burg_begin(
    s: &mut Saved,
    total: usize,
    rate: u32,
    ceiling: u32,
    count: usize,
) -> bool {
    let plan = burg::Plan::new(total, rate, ceiling, count);
    let result = plan.map(|p| s.job = Some(Job::Burg(p, Vec::new())));
    s.check(result)
}

/// The pitch track arrives first, times followed by frequencies.
#[unsafe(no_mangle)]
pub extern "C" fn scale_begin(s: &mut Saved, total: usize, rate: u32) -> bool {
    let (times, hz) = s.input.split_at(s.input.len() / 2);
    let plan = scale::Plan::new(total, rate, times, hz);
    let result = plan.map(|p| s.job = Some(Job::Scale(p)));
    s.check(result)
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_range(s: &Saved, length: bool) -> usize {
    let range = match &s.job {
        Some(Job::Burg(plan, _)) => plan.input(),
        Some(Job::Audio(p)) => p.input(),
        Some(Job::Score(p)) => p.input(),
        Some(Job::Scale(plan)) => plan.input(),
        None => None,
    };
    range.map_or(0, |r| if length { r.len() } else { r.start })
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_append(s: &mut Saved) -> bool {
    let result = match &mut s.job {
        Some(Job::Burg(plan, frames)) => plan.append(&s.input, frames),
        Some(Job::Audio(p)) => p.append(&s.input),
        Some(Job::Score(p)) => p.append(&s.input),
        Some(Job::Scale(plan)) => plan.append(&s.input),
        None => Err(InvalidArgument("missing analysis plan")),
    };
    s.check(result)
}

/// Number of output doubles, zero for an empty track or withheld scale, -1 on error.
#[unsafe(no_mangle)]
pub extern "C" fn saved_finish(s: &mut Saved) -> i32 {
    let result = match s.job.take() {
        Some(Job::Audio(p)) => p.finish(),
        Some(Job::Score(p)) => p.finish(),
        Some(Job::Burg(p, _)) if p.input().is_some() => Err(InvalidArgument("incomplete PCM")),
        Some(Job::Burg(_, frames)) => Ok(frames.into_flattened()),
        Some(Job::Scale(p)) => p.finish().map(|estimate| match estimate {
            scale::Estimate::Measured(fields) => fields.map(|(_, v)| v).to_vec(),
            scale::Estimate::Withheld(reason) => {
                s.message = reason;
                Vec::new()
            }
        }),
        None => Err(InvalidArgument("missing analysis plan")),
    };
    match result {
        Ok(out) => {
            s.input = out;
            s.input.len() as i32
        }
        Err(error) => {
            s.message = error.0;
            -1
        }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_output(s: &Saved) -> *const f64 {
    s.input.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn audio_begin(s: &mut Saved, n: usize, rate: u32, enabled: bool, min: f64) -> bool {
    let result = preprocess_saved_audio(n, rate, enabled, min).map(|p| s.job = Some(Job::Audio(p)));
    s.check(result)
}

#[unsafe(no_mangle)]
pub extern "C" fn score_begin(
    s: &mut Saved,
    total: usize,
    rate: u32,
    ceiling: u32,
    count: usize,
) -> bool {
    let result = Score::new(total, rate, ceiling, count, std::mem::take(&mut s.input))
        .map(|p| s.job = Some(Job::Score(Box::new(p))));
    s.check(result)
}

#[test]
fn finishing_before_the_last_block_rejects_partial_results() {
    let mut saved = Saved::default();
    assert!(audio_begin(&mut saved, 48000, 48000, true, 0.));
    assert_eq!(saved_finish(&mut saved), -1);
    assert!(burg_begin(&mut saved, 48000, 48000, 5500, 5));
    assert_eq!(saved_finish(&mut saved), -1);
    assert!(score_begin(&mut saved, 48000, 48000, 5500, 5));
    assert_eq!(saved_finish(&mut saved), -1);
}
