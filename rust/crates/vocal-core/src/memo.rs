//! A live session's caches of values that depend only on their key: FFT twiddles, Bluestein
//! chirps and kernel spectra, and windows.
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

use crate::fft::{BluesteinPlan, Complex};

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

/// One session's caches. Twiddles and Bluestein plans are keyed by length and whether the
/// sign is positive, windows by length. In steady state the live path runs radix 2 at three
/// sizes in both directions (4096, 8192 and 16384 points at 44.1 and 48 kHz), Bluestein at
/// three lengths forwards (the sibilant frame and the pitch and quality windows), the Hann
/// window at two lengths and the Hamming window at two (the sibilant and formant frames).
/// The spare entries hold warm-up's shorter lengths.
///
/// The bytes held grow with the configured rate. The longest transformed window is the
/// 120 ms quality window, `L` samples, so every radix-2 size is at most `M`, the power of
/// two at or above `2L - 1`, and the longest Hamming frame is the 25 ms sibilant frame, `H`
/// samples. Full caches of the longest distinct keys hold at most `2 * 8 * (M + M/2 + M/4 +
/// M/8)` bytes of twiddles, `4 * 16 * (L + M)` of Bluestein plans, `4 * 8 * L` of Hann and
/// `4 * 8 * H` of Hamming windows: `94 M + 96 L + 32 H` bytes of vectors, before their
/// `Arc` and entry headers. At 48 kHz (`L` = 5,760, `M` = 16,384, `H` = 1,200) that is
/// 2,131,456 bytes; at 192 kHz, the highest rate the config accepts (`L` = 23,040, `M` =
/// 65,536, `H` = 4,800), 8,525,824 bytes.
#[derive(Debug)]
pub struct Caches {
    pub(crate) twiddles: Lru<(usize, bool), Vec<Complex>>,
    pub(crate) bluestein: Lru<(usize, bool), BluesteinPlan>,
    pub(crate) hanning: Lru<usize, Vec<f64>>,
    pub(crate) hamming: Lru<usize, Vec<f64>>,
}

impl Default for Caches {
    fn default() -> Self {
        Self {
            twiddles: Lru::new(8),
            bluestein: Lru::new(4),
            hanning: Lru::new(4),
            hamming: Lru::new(4),
        }
    }
}

thread_local! {
    static INSTALLED: RefCell<Option<Caches>> = const { RefCell::new(None) };
}

/// Run `run` with `caches` installed on this thread, then take them back, also when `run`
/// panics. A call nested inside `run` with other caches restores these afterwards.
pub fn with_caches<T>(caches: &mut Caches, run: impl FnOnce() -> T) -> T {
    struct Restore<'a> {
        caches: &'a mut Caches,
        previous: Option<Caches>,
    }
    impl Drop for Restore<'_> {
        fn drop(&mut self) {
            let installed = INSTALLED.replace(self.previous.take());
            *self.caches = installed.expect("the caches stay installed during the call");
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
