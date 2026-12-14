//! Standalone research worker. The host writes one 20 ms packet between calls.
use super::stream::{Hold, Trial};
use std::cell::RefCell;
use vocal_core::memo::{Caches, with_caches};

#[derive(Default)]
enum Phase {
    #[default]
    Idle,
    First(Box<Hold>),
    Second(Box<Trial>),
}

#[derive(Default)]
struct Worker {
    caches: Caches,
    phase: Phase,
    pcm: Vec<f64>,
    output: String,
}

thread_local! {
    static STATE: RefCell<Worker> = RefCell::default();
}

#[unsafe(no_mangle)]
pub extern "C" fn begin() -> *mut f64 {
    STATE.with_borrow_mut(|s| {
        assert!(matches!(s.phase, Phase::Idle));
        s.phase = Phase::First(Box::new(with_caches(&mut s.caches, || {
            Hold::new(48_000, 9)
        })));
        s.pcm.resize(960, 0.0);
        s.pcm.as_mut_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn push(n: usize) -> usize {
    STATE.with_borrow_mut(|s| {
        let result = with_caches(&mut s.caches, || match &mut s.phase {
            Phase::First(hold) => {
                hold.push(&s.pcm[..n]);
                None
            }
            Phase::Second(trial) => trial.push(&s.pcm[..n]),
            Phase::Idle => panic!("packet outside a trial"),
        });
        let Some((ms, reading)) = result else {
            return 0;
        };
        s.output = reading.wire(Some(ms)).dump(false).unwrap();
        s.output.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn finish() -> usize {
    STATE.with_borrow_mut(|s| {
        with_caches(&mut s.caches, || match std::mem::take(&mut s.phase) {
            Phase::First(hold) => {
                s.phase = Phase::Second(Box::new(hold.start_second()));
                0
            }
            Phase::Second(trial) => {
                s.output = trial.finish().wire(None).dump(false).unwrap();
                s.output.len()
            }
            Phase::Idle => panic!("finish outside a trial"),
        })
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn result_ptr() -> *const u8 {
    STATE.with_borrow(|s| s.output.as_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn reset() {
    STATE.replace(Worker::default());
}
