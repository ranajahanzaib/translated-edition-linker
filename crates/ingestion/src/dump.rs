use anyhow::{Context, Result, bail};
use flate2::read::MultiGzDecoder;
use serde::Serialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::HashSet,
    fs::{self, File, OpenOptions},
    io::{self, BufRead, BufReader, Read, Write},
    path::{Path, PathBuf},
};

const MAX_DUMP_BYTES: u64 = 4_800_000_000;
const MAX_KEYS_FILE_BYTES: u64 = 100_000_000;
const MAX_KEYS: usize = 1_000_000;
const MAX_RECORD_LINE_BYTES: usize = 16 * 1024 * 1024;

#[derive(Debug, Serialize)]
pub struct DumpScanReport {
    pub input: String,
    pub output: String,
    pub compressed_bytes: u64,
    pub input_sha256: String,
    pub lines_scanned: u64,
    pub selected_records_written: u64,
    pub duplicate_selected_records: u64,
    pub malformed_rows: u64,
    pub oversized_rows: u64,
    pub requested_keys: usize,
    pub unmatched_keys: usize,
    pub output_bytes: u64,
    pub note: &'static str,
}

#[derive(Debug, Default)]
struct ScanCounts {
    lines_scanned: u64,
    selected_records_written: u64,
    duplicate_selected_records: u64,
    malformed_rows: u64,
    oversized_rows: u64,
}

struct HashingReader<R> {
    inner: R,
    hasher: Sha256,
    bytes: u64,
}

impl<R> HashingReader<R> {
    fn new(inner: R) -> Self {
        Self {
            inner,
            hasher: Sha256::new(),
            bytes: 0,
        }
    }
}

impl<R: Read> Read for HashingReader<R> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let read = self.inner.read(buffer)?;
        if read > 0 {
            self.hasher.update(&buffer[..read]);
            self.bytes = self.bytes.saturating_add(read as u64);
        }
        Ok(read)
    }
}

pub fn scan_gzip_dump(
    input: &Path,
    keys_file: &Path,
    output: &Path,
    max_input_bytes: u64,
    max_output_bytes: u64,
    max_record_line_bytes: usize,
) -> Result<DumpScanReport> {
    if max_input_bytes == 0 || max_input_bytes > MAX_DUMP_BYTES {
        bail!("--max-input-bytes must be between 1 and {MAX_DUMP_BYTES}");
    }
    if max_output_bytes == 0 || max_output_bytes > MAX_DUMP_BYTES {
        bail!("--max-output-bytes must be between 1 and {MAX_DUMP_BYTES}");
    }
    if max_record_line_bytes == 0 || max_record_line_bytes > MAX_RECORD_LINE_BYTES {
        bail!("--max-record-line-bytes must be between 1 and {MAX_RECORD_LINE_BYTES}");
    }
    if input == output {
        bail!("input and output paths must be different");
    }
    if output.exists() && input.canonicalize()? == output.canonicalize()? {
        bail!("input and output resolve to the same file");
    }
    let input_size = fs::metadata(input)
        .with_context(|| format!("reading input metadata for {}", input.display()))?
        .len();
    if input_size > max_input_bytes {
        bail!("compressed dump is {input_size} bytes, above --max-input-bytes ({max_input_bytes})");
    }
    let keys = load_keys(keys_file)?;
    let temp_path = temporary_path(output);
    let result = scan_inner(
        input,
        output,
        &temp_path,
        keys,
        input_size,
        max_output_bytes,
        max_record_line_bytes,
    );
    if result.is_err() {
        let _ = fs::remove_file(&temp_path);
    }
    result
}

fn load_keys(path: &Path) -> Result<HashSet<String>> {
    let size = fs::metadata(path)
        .with_context(|| format!("reading key-list metadata for {}", path.display()))?
        .len();
    if size > MAX_KEYS_FILE_BYTES {
        bail!("keys file exceeds the 100 MB limit");
    }
    let file = File::open(path).with_context(|| format!("opening keys file {}", path.display()))?;
    let mut keys = HashSet::new();
    for line in BufReader::new(file).lines() {
        let key = line?.trim().to_owned();
        if key.is_empty() {
            continue;
        }
        if key.len() > 256 {
            bail!("keys file contains an identifier longer than 256 bytes");
        }
        keys.insert(key);
        if keys.len() > MAX_KEYS {
            bail!("keys file exceeds the one-million-identifier limit");
        }
    }
    if keys.is_empty() {
        bail!("keys file contains no identifiers");
    }
    Ok(keys)
}

fn scan_inner(
    input: &Path,
    output: &Path,
    temp_path: &Path,
    keys: HashSet<String>,
    compressed_bytes: u64,
    max_output_bytes: u64,
    max_line_bytes: usize,
) -> Result<DumpScanReport> {
    if let Some(parent) = output
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
    {
        fs::create_dir_all(parent)
            .with_context(|| format!("creating output directory {}", parent.display()))?;
    }
    let file =
        File::open(input).with_context(|| format!("opening local dump {}", input.display()))?;
    let hashing_reader = HashingReader::new(BufReader::new(file));
    let decoder = MultiGzDecoder::new(hashing_reader);
    let mut reader = BufReader::new(decoder);
    let mut output_file = OpenOptions::new()
        .create(true)
        .truncate(true)
        .write(true)
        .open(temp_path)
        .with_context(|| format!("creating temporary output {}", temp_path.display()))?;
    let mut output_bytes = 0u64;
    let mut counts = ScanCounts::default();
    let mut seen = HashSet::new();

    loop {
        match read_bounded_line(&mut reader, max_line_bytes)? {
            BoundedLine::End => break,
            BoundedLine::Oversized => {
                counts.lines_scanned += 1;
                counts.oversized_rows += 1;
            }
            BoundedLine::Line(mut line) => {
                counts.lines_scanned += 1;
                while matches!(line.last(), Some(b'\n' | b'\r')) {
                    line.pop();
                }
                let mut columns = line.splitn(5, |byte| *byte == b'\t');
                let record_type = columns.next();
                let key = columns
                    .next()
                    .and_then(|value| std::str::from_utf8(value).ok());
                let revision = columns
                    .next()
                    .and_then(|value| std::str::from_utf8(value).ok());
                let last_modified = columns
                    .next()
                    .and_then(|value| std::str::from_utf8(value).ok());
                let json = columns.next();
                let (Some(record_type), Some(key), Some(revision), Some(last_modified), Some(json)) =
                    (record_type, key, revision, last_modified, json)
                else {
                    counts.malformed_rows += 1;
                    continue;
                };
                if !keys.contains(key) {
                    continue;
                }
                if seen.contains(key) {
                    counts.duplicate_selected_records += 1;
                    continue;
                }
                let record: Value = match serde_json::from_slice::<Value>(json) {
                    Ok(value) if value.is_object() => value,
                    _ => {
                        counts.malformed_rows += 1;
                        continue;
                    }
                };
                let selected = serde_json::json!({
                    "source_id": key,
                    "record_type": std::str::from_utf8(record_type).unwrap_or(""),
                    "revision": revision,
                    "last_modified": last_modified,
                    "record": record,
                });
                let mut encoded = serde_json::to_vec(&selected)?;
                encoded.push(b'\n');
                if output_bytes.saturating_add(encoded.len() as u64) > max_output_bytes {
                    bail!(
                        "selected records exceed --max-output-bytes ({max_output_bytes}); temporary output removed"
                    );
                }
                output_file
                    .write_all(&encoded)
                    .context("writing selected JSONL record")?;
                output_bytes += encoded.len() as u64;
                counts.selected_records_written += 1;
                seen.insert(key.to_owned());
            }
        }
    }
    output_file.flush().context("flushing selected records")?;
    output_file.sync_all().context("syncing selected records")?;
    drop(output_file);

    let decoder = reader.into_inner();
    let hashing_reader = decoder.into_inner();
    let digest = hex::encode(hashing_reader.hasher.finalize());
    let bytes_read = hashing_reader.bytes;
    if bytes_read != compressed_bytes {
        bail!(
            "compressed input read {bytes_read} bytes but file metadata reported {compressed_bytes}"
        );
    }
    fs::rename(temp_path, output)
        .with_context(|| format!("promoting completed output {}", output.display()))?;
    let unmatched = keys.len().saturating_sub(seen.len());
    Ok(DumpScanReport {
        input: input.display().to_string(),
        output: output.display().to_string(),
        compressed_bytes,
        input_sha256: digest,
        lines_scanned: counts.lines_scanned,
        selected_records_written: counts.selected_records_written,
        duplicate_selected_records: counts.duplicate_selected_records,
        malformed_rows: counts.malformed_rows,
        oversized_rows: counts.oversized_rows,
        requested_keys: keys.len(),
        unmatched_keys: unmatched,
        output_bytes,
        note: "Scanned an already-local gzip dump. Only explicitly requested identifiers were written; no source data was downloaded.",
    })
}

enum BoundedLine {
    End,
    Line(Vec<u8>),
    Oversized,
}

fn read_bounded_line(reader: &mut impl BufRead, maximum: usize) -> io::Result<BoundedLine> {
    let mut line = Vec::with_capacity(maximum.min(64 * 1024));
    let mut oversized = false;
    loop {
        let available = reader.fill_buf()?;
        if available.is_empty() {
            return if line.is_empty() && !oversized {
                Ok(BoundedLine::End)
            } else if oversized {
                Ok(BoundedLine::Oversized)
            } else {
                Ok(BoundedLine::Line(line))
            };
        }
        let newline = available.iter().position(|byte| *byte == b'\n');
        let consumed = newline.map_or(available.len(), |index| index + 1);
        if line.len().saturating_add(consumed) > maximum {
            oversized = true;
        } else if !oversized {
            line.extend_from_slice(&available[..consumed]);
        }
        reader.consume(consumed);
        if newline.is_some() {
            return if oversized {
                Ok(BoundedLine::Oversized)
            } else {
                Ok(BoundedLine::Line(line))
            };
        }
    }
}

fn temporary_path(output: &Path) -> PathBuf {
    let mut value = output.as_os_str().to_owned();
    value.push(format!(".{}.tmp", std::process::id()));
    PathBuf::from(value)
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{Compression, write::GzEncoder};
    use std::{
        fs,
        io::Cursor,
        sync::atomic::{AtomicU64, Ordering},
        time::{SystemTime, UNIX_EPOCH},
    };

    fn temp_dir() -> PathBuf {
        static NEXT_TEMP_DIR: AtomicU64 = AtomicU64::new(0);
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let sequence = NEXT_TEMP_DIR.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "lineage-dump-test-{}-{nonce}-{sequence}",
            std::process::id()
        ));
        fs::create_dir(&path).unwrap();
        path
    }

    #[test]
    fn reads_gzip_dump_rows_and_writes_only_requested_keys() {
        let directory = temp_dir();
        let input = directory.join("tiny.txt.gz");
        let keys = directory.join("keys.txt");
        let output = directory.join("selected.jsonl");
        let lines = concat!(
            "/type/work\t/works/OL1W\t3\t2026-01-01T00:00:00Z\t{\"key\":\"/works/OL1W\",\"title\":\"One\"}\n",
            "/type/work\t/works/OL2W\t5\t2026-01-01T00:00:00Z\t{\"key\":\"/works/OL2W\",\"title\":\"Two\"}\n",
        );
        let mut gzip = GzEncoder::new(Vec::new(), Compression::fast());
        gzip.write_all(lines.as_bytes()).unwrap();
        fs::write(&input, gzip.finish().unwrap()).unwrap();
        fs::write(&keys, "/works/OL2W\n/works/OL404W\n").unwrap();

        let report = scan_gzip_dump(&input, &keys, &output, 10_000, 10_000, 4096).unwrap();
        let data = fs::read_to_string(&output).unwrap();
        assert_eq!(report.lines_scanned, 2);
        assert_eq!(report.selected_records_written, 1);
        assert_eq!(report.unmatched_keys, 1);
        assert!(data.contains("/works/OL2W"));
        assert!(!data.contains("/works/OL1W"));
        assert_eq!(
            report.input_sha256,
            hex::encode(Sha256::digest(fs::read(&input).unwrap()))
        );
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn bounded_line_reader_discards_oversized_rows_without_unbounded_allocation() {
        let mut input = Cursor::new(b"123456789\ntiny\n".to_vec());
        assert!(matches!(
            read_bounded_line(&mut input, 5).unwrap(),
            BoundedLine::Oversized
        ));
        assert!(
            matches!(read_bounded_line(&mut input, 5).unwrap(), BoundedLine::Line(line) if line == b"tiny\n")
        );
    }

    #[test]
    fn rejects_compressed_inputs_over_the_configured_limit() {
        let directory = temp_dir();
        let input = directory.join("dump.gz");
        let keys = directory.join("keys");
        let output = directory.join("out.jsonl");
        fs::write(&input, b"not needed").unwrap();
        fs::write(&keys, "/works/OL1W\n").unwrap();
        let err = scan_gzip_dump(&input, &keys, &output, 1, 100, 100).unwrap_err();
        assert!(err.to_string().contains("above --max-input-bytes"));
        assert!(!output.exists());
        let _ = fs::remove_dir_all(directory);
    }

    #[test]
    fn output_limit_does_not_promote_partial_records_or_replace_existing_output() {
        let directory = temp_dir();
        let input = directory.join("tiny.txt.gz");
        let keys = directory.join("keys.txt");
        let output = directory.join("selected.jsonl");
        let mut gzip = GzEncoder::new(Vec::new(), Compression::fast());
        gzip.write_all(b"/type/work\t/works/OL1W\t3\tdate\t{\"key\":\"/works/OL1W\"}\n")
            .unwrap();
        fs::write(&input, gzip.finish().unwrap()).unwrap();
        fs::write(&keys, "/works/OL1W\n").unwrap();
        fs::write(&output, b"previous snapshot\n").unwrap();
        let error = scan_gzip_dump(&input, &keys, &output, 10_000, 1, 4096).unwrap_err();
        assert!(error.to_string().contains("--max-output-bytes"));
        assert_eq!(fs::read(&output).unwrap(), b"previous snapshot\n");
        assert!(!temporary_path(&output).exists());
        let _ = fs::remove_dir_all(directory);
    }
}
