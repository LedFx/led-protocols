//! Slices at the end of what may be read.

/// Where a slice lies.
#[derive(Clone, Copy, Debug)]
pub enum Place {
    /// Right after a page that nobody may touch.
    Front,
    /// Right before one.
    Back,
    /// So many elements after the front.
    At(usize),
}

/// Call `f` with a copy of `values` at this place. Whatever reads or writes past the edge
/// of the pages ends the program, also an instruction that no sanitizer knows, and a write
/// next to the slice is found afterwards. Slices that are used at the same time need
/// different slots.
#[cfg(not(miri))]
pub fn placed<T: Copy, R>(
    slot: usize,
    place: Place,
    values: &[T],
    f: impl FnOnce(&mut [T]) -> R,
) -> R {
    const AROUND: u8 = 0xa5;
    let room = pages::slot(slot);
    let bytes = size_of_val(values);
    assert!(bytes <= pages::SIZE);
    let start = match place {
        Place::Front => 0,
        Place::Back => pages::SIZE - bytes,
        Place::At(n) => (n * size_of::<T>()).min(pages::SIZE - bytes),
    };
    let end = start + bytes;
    let before = start.saturating_sub(256)..start;
    let after = end..(end + 256).min(pages::SIZE);
    // SAFETY: all offsets are within the pages of this slot, which live as long as the
    // thread. They are aligned for T, as the size of a page is a multiple of T's and the
    // distance from either end is, too. Nothing else uses the slot until `f` returns.
    unsafe {
        room.add(before.start).write_bytes(AROUND, before.len());
        room.add(after.start).write_bytes(AROUND, after.len());
        let data = room.add(start).cast::<T>();
        data.copy_from_nonoverlapping(values.as_ptr(), values.len());
        let result = f(std::slice::from_raw_parts_mut(data, values.len()));
        for margin in [before, after] {
            let bytes = std::slice::from_raw_parts(room.add(margin.start), margin.len());
            let untouched = bytes == &[AROUND; 256][..margin.len()];
            assert!(untouched, "written next to {start}..{end}");
        }
        result
    }
}
/// Miri knows the bounds of each allocation itself.
#[cfg(miri)]
pub fn placed<T: Copy, R>(
    _slot: usize,
    _place: Place,
    values: &[T],
    f: impl FnOnce(&mut [T]) -> R,
) -> R {
    f(&mut values.to_vec().into_boxed_slice())
}

#[cfg(not(miri))]
mod pages {
    use std::ptr;

    /// A multiple of every page size there is, with room for the longest frame: 4095 LEDs of
    /// four channels in f64.
    pub const SIZE: usize = 128 * 1024;

    thread_local! {
        static SLOTS: [*mut u8; 3] = [map(), map(), map()];
    }
    pub fn slot(n: usize) -> *mut u8 {
        SLOTS.with(|slots| slots[n])
    }
    /// Pages to use between two that nobody may touch.
    fn map() -> *mut u8 {
        // SAFETY: a new mapping at an address of the system's choice, and a change of the
        // middle of it.
        unsafe {
            let all = libc::mmap(
                ptr::null_mut(),
                3 * SIZE,
                libc::PROT_NONE,
                libc::MAP_PRIVATE | libc::MAP_ANON,
                -1,
                0,
            );
            assert_ne!(all, libc::MAP_FAILED);
            let middle = all.cast::<u8>().add(SIZE);
            let flags = libc::PROT_READ | libc::PROT_WRITE;
            assert_eq!(libc::mprotect(middle.cast(), SIZE, flags), 0);
            middle
        }
    }
}
