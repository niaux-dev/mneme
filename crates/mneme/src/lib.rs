//! Mneme: the common data model of Daedalus, in Rust.
//!
//! Reads, verifies and writes Mneme items (a plot description, its data table and its record)
//! as `.mneme.json` or `.mneme.parquet` files, byte-compatible with the Python package in this
//! repository: both compute the same content ids and record hashes, checked against the shared
//! examples in `tests/conformance`. The format is described in `docs/format.md`.
//!
//! ```no_run
//! let item = mneme::read("hist.mneme.parquet")?;          // verifies content hash and record
//! println!("{} {}", item.id(), item.record["core"]["stage"]);
//! let signed = item.amend("signoff", serde_json::json!({"tag": "approved"}), "alice", "2026-12-07T10:00:00Z")?;
//! mneme::write(&signed, "hist.mneme.parquet")?;
//! # Ok::<(), mneme::Error>(())
//! ```

pub mod canon;
pub mod item;
pub mod plot;
pub mod record;
pub mod table;

pub use item::{Item, content_id, plot_item, read, read_unverified, write};
pub use plot::{Axis, Panel, PlotDescription, Series};
pub use record::Origin;
pub use table::{Column, ColumnData, Table};

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("canonical form: {0}")]
    Canon(String),
    #[error("plot: {0}")]
    Plot(String),
    #[error("record: {0}")]
    Record(String),
    #[error("item: {0}")]
    Item(String),
    #[error(transparent)]
    Io(#[from] std::io::Error),
}
