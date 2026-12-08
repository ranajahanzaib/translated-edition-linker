use anyhow::Result;
use serde::Serialize;
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize)]
pub struct PartitionManifest {
    pub total_records: usize,
    pub partition_size: usize,
    pub partitions: Vec<String>,
}

pub struct PartitionWriter {
    dir: PathBuf,
    partition_size: usize,
    current_index: usize,
    current_count: usize,
    total_records: usize,
    writer: Option<BufWriter<File>>,
    partitions: Vec<String>,
}

impl PartitionWriter {
    pub fn new(dir: &Path, partition_size: usize) -> Result<Self> {
        fs::create_dir_all(dir)?;
        Ok(Self {
            dir: dir.to_path_buf(),
            partition_size: partition_size.max(1),
            current_index: 0,
            current_count: 0,
            total_records: 0,
            writer: None,
            partitions: Vec::new(),
        })
    }

    pub fn write_record(&mut self, line: &str) -> Result<()> {
        if self.writer.is_none() || self.current_count >= self.partition_size {
            if let Some(mut w) = self.writer.take() {
                w.flush()?;
            }
            let filename = format!("part-{:05}.jsonl", self.current_index);
            let path = self.dir.join(&filename);
            self.writer = Some(BufWriter::new(File::create(path)?));
            self.partitions.push(filename);
            self.current_index += 1;
            self.current_count = 0;
        }
        if let Some(w) = self.writer.as_mut() {
            writeln!(w, "{line}")?;
            self.current_count += 1;
            self.total_records += 1;
        }
        Ok(())
    }

    pub fn finish(mut self) -> Result<PartitionManifest> {
        if let Some(mut w) = self.writer.take() {
            w.flush()?;
        }
        let manifest = PartitionManifest {
            total_records: self.total_records,
            partition_size: self.partition_size,
            partitions: self.partitions,
        };
        let manifest_path = self.dir.join("partition-manifest.json");
        fs::write(manifest_path, serde_json::to_string_pretty(&manifest)?)?;
        Ok(manifest)
    }
}

#[cfg(test)]
mod tests {
    use super::PartitionWriter;

    #[test]
    fn splits_records_into_bounded_partitions_and_writes_manifest() {
        let dir = std::env::temp_dir().join("literary_lineage_partition_test");
        let _ = std::fs::remove_dir_all(&dir);
        let mut pw = PartitionWriter::new(&dir, 2).unwrap();
        for i in 0..5 {
            pw.write_record(&format!(r#"{{"id":{i}}}"#)).unwrap();
        }
        let manifest = pw.finish().unwrap();
        assert_eq!(manifest.total_records, 5);
        assert_eq!(manifest.partitions.len(), 3);
        assert!(dir.join("partition-manifest.json").exists());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
