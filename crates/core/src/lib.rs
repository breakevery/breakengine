//! Trusted, deterministic policy and ordering. Platform effects are capabilities.
#![forbid(unsafe_code)]
pub mod audit;
mod bus;
pub mod history;
pub mod plan;
pub mod runtime;
