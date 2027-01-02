use super::*;
use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;
struct Counting;
thread_local! {
    static ALLOCATIONS: Cell<usize> = const { Cell::new(0) };
    /// What `freed_with` looks for, and how many blocks had it.
    static SECRET: Cell<Option<[u8; 16]>> = const { Cell::new(None) };
    static FREED: Cell<usize> = const { Cell::new(0) };
}
// SAFETY: the system's allocator keeps the rules, and gets every call as it came. To count and
// to compare allocates nothing, so it can't come back here: these cells are there from the
// thread's start.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        ALLOCATIONS.with(|n| n.set(n.get() + 1));
        // SAFETY: the caller keeps the rules, which are the same.
        unsafe { System.alloc(layout) }
    }
    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        if let Some(secret) = SECRET.get()
            && layout.size() >= secret.len()
            // SAFETY: the block has that many bytes, and nobody uses it any more.
            && (0..secret.len()).all(|i| unsafe { ptr.add(i).read_volatile() } == secret[i])
        {
            FREED.set(FREED.get() + 1);
        }
        // SAFETY: the caller keeps the rules, and what it frees came from System.
        unsafe { System.dealloc(ptr, layout) }
    }
    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 {
        ALLOCATIONS.with(|n| n.set(n.get() + 1));
        // SAFETY: as for dealloc.
        unsafe { System.realloc(ptr, layout, size) }
    }
}
#[global_allocator]
static ALLOCATOR: Counting = Counting;

/// Two universes, a few slots into the first. 93 is what no light may write over.
fn e131_banks() -> Banks {
    let spans = vec![(0, 0, 7, 505), (1, 505, 0, 8)];
    Banks::new(vec![vec![93; 638]; 2], spans, 513, 126).unwrap()
}

#[test]
fn atomicity_and_zero_allocations_after_warmup() {
    let mut banks = e131_banks();
    banks.levels.floats.fill(1.9);
    banks.prepare(1).unwrap();
    banks.commit();
    let committed = banks.committed.clone();
    let staging = banks.staging.clone();
    banks.levels.floats[512] = f32::NAN;
    assert!(banks.prepare(1).is_err());
    assert_eq!(banks.committed, committed);
    assert_eq!(banks.staging, staging);
    banks.levels.floats.fill(12.0);
    banks.levels.bytes.fill(12);
    banks.levels.doubles.fill(12.0);
    let before = ALLOCATIONS.with(Cell::get);
    for kind in 0..=2 {
        for _ in 0..1000 {
            banks.prepare(kind).unwrap();
            banks.commit();
        }
    }
    assert_eq!(ALLOCATIONS.with(Cell::get), before);
    assert_eq!(banks.committed[0][125], 93);
    assert_eq!(banks.committed[0][133], 12);
}

pub(crate) fn allocation_count() -> usize {
    ALLOCATIONS.with(Cell::get)
}

/// How many blocks that this thread frees in the call still begin with the secret. It looks
/// at them before the allocator does, which may write over them itself.
pub(crate) fn freed_with(secret: [u8; 16], call: impl FnOnce()) -> usize {
    FREED.set(0);
    SECRET.set(Some(secret));
    call();
    SECRET.set(None);
    FREED.get()
}

#[test]
fn a_freed_block_with_a_secret_is_noticed() {
    let secret = [7; 16];
    let (bare, longer) = (secret.to_vec(), [7_u8; 40].to_vec());
    let mut overwritten = secret.to_vec();
    overwritten[3] = 0;
    assert_eq!(freed_with(secret, || drop((bare, longer, overwritten))), 2);
}

#[test]
fn failed_conversion_never_scatters_any_packet() {
    for kind in [1, 2] {
        for position in [0, 7, 512] {
            let mut banks = e131_banks();
            banks.levels.floats.fill(17.9);
            banks.levels.doubles.fill(17.9);
            let staging = banks.staging.clone();
            let committed = banks.committed.clone();
            banks.levels.floats[position] = f32::NAN;
            banks.levels.doubles[position] = f64::NAN;
            assert!(banks.prepare(kind).is_err());
            assert_eq!(banks.staging, staging);
            assert_eq!(banks.committed, committed);
            banks.levels.floats[position] = -0.5;
            banks.levels.doubles[position] = -0.5;
            banks.prepare(kind).unwrap();
            assert_eq!(banks.levels.channels[position], 0);
            assert_eq!(banks.levels.channels[(position + 1) % 513], 17);
        }
    }
}
