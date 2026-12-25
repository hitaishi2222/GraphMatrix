//! Bridge protocol DTOs, embedded design fixture and sidecar client.

pub mod client;
pub mod dto;

pub use client::BridgeClient;
pub use dto::*;

use std::sync::OnceLock;

/// The golden demo snapshot that mirrors `ui_plan.fig`.
pub fn demo_snapshot() -> AppSnapshot {
    static SNAPSHOT: OnceLock<AppSnapshot> = OnceLock::new();
    SNAPSHOT
        .get_or_init(|| {
            serde_json::from_str(include_str!("../../../contracts/demo_snapshot.json"))
                .expect("embedded demo snapshot is valid")
        })
        .clone()
}

pub const PROTOCOL_VERSION: u32 = 1;
