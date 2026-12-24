//! Windows reference adapter and restricted command line.
pub mod codec;
#[cfg(not(all(windows, target_arch = "x86_64")))]
compile_error!(
    "This reference adapter requires Windows x86_64 AppContainer. No isolation fallback."
);
pub mod adapter;
pub mod entry;
#[cfg(windows)]
pub mod sandbox;
pub mod store;
