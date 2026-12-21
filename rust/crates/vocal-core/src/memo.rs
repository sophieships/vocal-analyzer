//! A live session's caches of values that depend only on their key: FFT plans (twiddles,
//! Bluestein chirps and kernel spectra), the real transforms' split twiddles, and windows.
//!
//! A cached value is computed on a miss by the same function, in the same order, as an
//! uncached call computes it, so a hit returns the same bits. Each cache keeps a fixed
//! number of entries and evicts the least recently used, as NumPy's pocketfft plan cache
//! does.
//!
//! Each `StreamingAnalyzer` owns its `Caches` and installs them on its thread for the
//! length of one `accept_samples` call. A session therefore reads only entries it filled,
//! and freeing it frees them. Outside such a call, `cached` computes every value afresh.

use std::cell::RefCell;
use std::sync::Arc;

use crate::fft::{Complex, Plan};

/// At most `capacity` entries, the least recently used first.
#[derive(Debug)]
pub(crate) struct Lru<K, V> {
    capacity: usize,
    entries: Vec<(K, Arc<V>)>,
}

impl<K: Copy + PartialEq, V> Lru<K, V> {
    const fn new(capacity: usize) -> Self {
        Self {
            capacity,
            entries: Vec::new(),
        }
    }

    fn get(&mut self, key: K) -> Option<Arc<V>> {
        let position = self.entries.iter().position(|(cached, _)| *cached == key)?;
        let entry = self.entries.remove(position);
        let value = Arc::clone(&entry.1);
        self.entries.push(entry);
        Some(value)
    }

    fn insert(&mut self, key: K, value: Arc<V>) {
        if self.entries.len() == self.capacity {
            self.entries.remove(0);
        }
        self.entries.push((key, value));
    }
}

/// One session's caches, each keyed by length. A plan serves forward and inverse transforms.
/// In steady state at 44.1 and 48 kHz the live path runs six complex transforms, the halves
/// of its six even real lengths (the pitch transforms at 1024, 8192 and 16384 points, the
/// quality window, the sibilant frame and the lower-octave window), each with a plan and
/// split twiddles, the Hann window at two lengths and the Hamming window at two (the
/// sibilant and formant frames). At a rate whose window half has a prime factor above 31
/// that window's plan is Bluestein's, which uses a Stockham plan of its own. The spare
/// entries hold warm-up's shorter lengths.
///
/// The bytes held grow with the configured rate. The longest transformed window is the
/// 120 ms quality window, `L` samples, so every real length is at most `M`, the power of
/// two at or above `2L - 1`, and the longest Hamming frame is the 25 ms sibilant frame, `H`
/// samples. A plan holds at most `16 (L + M)` bytes (a Stockham plan of `k <= M` points 16
/// `k`, a Bluestein plan of `k <= L` points `16 (k + M)`) and split twiddles of `n` points
/// `16 (n / 4 + 1)`, so full caches hold at most `12 * 16 (L + M)` bytes of plans, `8 * 16
/// (M / 4 + 1)` of split twiddles, `4 * 8 * L` of Hann and `4 * 8 * H` of Hamming windows:
/// `224 L + 224 M + 32 H + 128` bytes of vectors, before their `Arc` and entry headers. At
/// 48 kHz (`L` = 5,760, `M` = 16,384, `H` = 1,200) that is 4,998,784 bytes, of which the
/// steady state's plans and split twiddles fill 436,896 (18,200 and 9,106 twiddles); at
/// 192 kHz, the highest rate the config accepts (`L` = 23,040, `M` = 65,536, `H` = 4,800),
/// 19,994,752 bytes.
#[derive(Debug)]
pub struct Caches {
    pub(crate) fft_plans: Lru<usize, Plan>,
    pub(crate) fft_splits: Lru<usize, Vec<Complex>>,
    pub(crate) hanning: Lru<usize, Vec<f64>>,
    pub(crate) hamming: Lru<usize, Vec<f64>>,
}

impl Default for Caches {
    fn default() -> Self {
        Self {
            fft_plans: Lru::new(12),
            fft_splits: Lru::new(8),
            hanning: Lru::new(4),
            hamming: Lru::new(4),
        }
    }
}

thread_local! {
    static INSTALLED: RefCell<Option<Caches>> = const { RefCell::new(None) };
}

/// Run `run` with `caches` installed on this thread, then take them back, also when `run`
/// panics. A call nested inside `run` with other caches restores these afterward.
pub fn with_caches<T>(caches: &mut Caches, run: impl FnOnce() -> T) -> T {
    struct Restore<'a> {
        caches: &'a mut Caches,
        previous: Option<Caches>,
    }
    impl Drop for Restore<'_> {
        fn drop(&mut self) {
            let Some(installed) = INSTALLED.replace(self.previous.take()) else {
                unreachable!("only this guard removes a cache and nested guards restore it first");
            };
            *self.caches = installed;
        }
    }
    let previous = INSTALLED.replace(Some(core::mem::take(caches)));
    let _restore = Restore { caches, previous };
    run()
}

/// The value the installed cache `select` holds for `key`, or `make()`, stored before it is
/// returned. `make` runs outside the cache's borrow, so it may use other caches.
pub(crate) fn cached<K: Copy + PartialEq, V>(
    select: fn(&mut Caches) -> &mut Lru<K, V>,
    key: K,
    make: impl FnOnce() -> V,
) -> Arc<V> {
    let hit = INSTALLED.with_borrow_mut(|caches| caches.as_mut().map(|c| select(c).get(key)));
    match hit {
        Some(Some(value)) => value,
        Some(None) => {
            let value = Arc::new(make());
            INSTALLED.with_borrow_mut(|caches| {
                if let Some(caches) = caches.as_mut() {
                    select(caches).insert(key, Arc::clone(&value));
                }
            });
            value
        }
        None => Arc::new(make()),
    }
}
