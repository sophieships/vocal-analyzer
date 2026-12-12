//! Each synchronous analysis owns its input block and output until saved_free.
use vocal_core::{InvalidArgument, burg, resonance_scale_batch as scale};

#[derive(Debug)]
enum Job {
    Burg(burg::Plan, Vec<burg::Frame>),
    Scale(scale::Plan),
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
        Some(Job::Scale(plan)) => plan.input(),
        None => None,
    };
    range.map_or(0, |r| if length { r.len() } else { r.start })
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_append(s: &mut Saved) -> bool {
    let result = match &mut s.job {
        Some(Job::Burg(plan, frames)) => plan.append(&s.input, frames),
        Some(Job::Scale(plan)) => plan.append(&s.input),
        None => Err(InvalidArgument("missing analysis plan")),
    };
    s.check(result)
}

/// Number of output doubles, zero for an empty track or withheld scale, -1 on error.
#[unsafe(no_mangle)]
pub extern "C" fn saved_finish(s: &mut Saved) -> i32 {
    match &s.job {
        Some(Job::Burg(_, frames)) => return frames.as_flattened().len() as i32,
        Some(Job::Scale(plan)) => match plan.finish() {
            Ok(scale::Estimate::Measured(fields)) => {
                s.input.clear();
                s.input.extend(fields.map(|(_, v)| v));
                return s.input.len() as i32;
            }
            Ok(scale::Estimate::Withheld(reason)) => {
                s.message = reason;
                return 0;
            }
            Err(error) => s.message = error.0,
        },
        None => s.message = "missing analysis plan",
    }
    -1
}

#[unsafe(no_mangle)]
pub extern "C" fn saved_output(s: &Saved) -> *const f64 {
    match &s.job {
        Some(Job::Burg(_, frames)) => frames.as_flattened().as_ptr(),
        _ => s.input.as_ptr(),
    }
}
