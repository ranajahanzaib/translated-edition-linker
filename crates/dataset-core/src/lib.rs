use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SourceRecord {
    pub source: String,
    pub key: String,
    pub revision: Option<String>,
    pub retrieved_at: String,
    pub data: Value,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Manifest {
    pub source: String,
    pub url: String,
    pub retrieved_at: String,
    pub bytes: u64,
    pub sha256: String,
    pub record_count: u64,
    pub parser_version: String,
}
