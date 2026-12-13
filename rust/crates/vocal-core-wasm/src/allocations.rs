//! The module's live heap allocations, counted so a test can find a leak smaller than the
//! 64 KiB page the linear memory grows by.
//!
//! The allocator wraps the target's default one. The target is single-threaded, so each
//! counter update is a plain addition.

use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering};

static LIVE_BYTES: AtomicUsize = AtomicUsize::new(0);
static LIVE_COUNT: AtomicUsize = AtomicUsize::new(0);

#[derive(Debug)]
struct Counting;

#[global_allocator]
static ALLOCATOR: Counting = Counting;

fn allocated(pointer: *mut u8, size: usize) -> *mut u8 {
    if !pointer.is_null() {
        LIVE_BYTES.fetch_add(size, Ordering::Relaxed);
        LIVE_COUNT.fetch_add(1, Ordering::Relaxed);
    }
    pointer
}

// SAFETY: every call forwards to `System` with the caller's arguments unchanged.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: GlobalAlloc's caller supplies a valid nonzero layout, passed unchanged.
        allocated(unsafe { System.alloc(layout) }, layout.size())
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        // SAFETY: The caller supplies a valid nonzero layout. Accounting
        // leaves the alignment and zeroed contents from System intact.
        allocated(unsafe { System.alloc_zeroed(layout) }, layout.size())
    }

    unsafe fn dealloc(&self, pointer: *mut u8, layout: Layout) {
        // SAFETY: All live blocks came from System. The caller returns this block
        // with its original layout and gives up access to it.
        unsafe { System.dealloc(pointer, layout) };
        LIVE_BYTES.fetch_sub(layout.size(), Ordering::Relaxed);
        LIVE_COUNT.fetch_sub(1, Ordering::Relaxed);
    }

    unsafe fn realloc(&self, pointer: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        // SAFETY: The caller supplies the live System block, its current layout
        // and a nonzero size valid at that alignment. Only System touches the block.
        let moved = unsafe { System.realloc(pointer, layout, new_size) };
        if !moved.is_null() {
            LIVE_BYTES.fetch_add(new_size, Ordering::Relaxed);
            LIVE_BYTES.fetch_sub(layout.size(), Ordering::Relaxed);
        }
        moved
    }
}

/// The bytes of the allocations not yet freed.
#[unsafe(no_mangle)]
pub extern "C" fn live_allocation_bytes() -> usize {
    LIVE_BYTES.load(Ordering::Relaxed)
}

/// The number of allocations not yet freed.
#[unsafe(no_mangle)]
pub extern "C" fn live_allocation_count() -> usize {
    LIVE_COUNT.load(Ordering::Relaxed)
}
