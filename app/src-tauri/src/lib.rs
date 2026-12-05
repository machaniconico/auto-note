pub mod error;
mod jobobject;
pub mod open_path;
pub mod rpc;
pub mod sidecar;
pub mod supervisor;

#[cfg(feature = "desktop")]
mod log;

#[cfg(feature = "desktop")]
mod desktop;
#[cfg(feature = "desktop")]
pub use desktop::run;
