use anyhow::{Context, Result, bail};
use clap::Parser;
use sha2::{Digest, Sha256};
use std::{path::PathBuf, time::Duration};
use tokio::{fs::File, io::AsyncWriteExt};
use tracing::{info, warn};

mod dump;
mod partition;

const ABSOLUTE_CAP: u64 = 4_800_000_000;
#[derive(Parser)]
#[command(about = "Bounded Open Library record fetcher for Literary Lineage")]
struct Args {
    #[arg(
        long,
        help = "Scan an already-local Open Library .txt.gz dump for explicit keys"
    )]
    scan_dump: bool,
    #[arg(long, requires = "scan_dump")]
    input: Option<PathBuf>,
    #[arg(long, requires = "scan_dump")]
    keys_file: Option<PathBuf>,
    #[arg(long, default_value = "https://openlibrary.org/works/OL263420W.json")]
    url: String,
    #[arg(long)]
    output: PathBuf,
    #[arg(long, default_value_t = 10_000_000)]
    max_bytes: u64,
    #[arg(long, default_value_t = 100_000_000, requires = "scan_dump")]
    max_input_bytes: u64,
    #[arg(long, default_value_t = 100_000_000, requires = "scan_dump")]
    max_output_bytes: u64,
    #[arg(long, default_value_t = 4_194_304, requires = "scan_dump")]
    max_record_line_bytes: usize,
    #[arg(long, help = "Resume partial HTTP download using Range requests")]
    resume: bool,
    #[arg(long, help = "Optional directory for partitioned JSONL output")]
    partition_dir: Option<PathBuf>,
    #[arg(long, default_value_t = 1000)]
    partition_size: usize,
}

fn is_allowed_source_url(value: &str) -> bool {
    reqwest::Url::parse(value).is_ok_and(|url| {
        url.scheme() == "https"
            && url.host_str() == Some("openlibrary.org")
            && url.username().is_empty()
            && url.password().is_none()
    })
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt().with_env_filter("info").init();
    let args = Args::parse();
    if args.scan_dump {
        let input = args.input.context("--input is required with --scan-dump")?;
        let keys_file = args
            .keys_file
            .context("--keys-file is required with --scan-dump")?;
        let report = dump::scan_gzip_dump(
            &input,
            &keys_file,
            &args.output,
            args.max_input_bytes,
            args.max_output_bytes,
            args.max_record_line_bytes,
        )?;
        info!(input=%report.input, output=%report.output, selected=report.selected_records_written, scanned=report.lines_scanned, sha256=%report.input_sha256, "local dump scan completed");
        println!("{}", serde_json::to_string_pretty(&report)?);
        return Ok(());
    }
    if args.max_bytes == 0 || args.max_bytes > ABSOLUTE_CAP {
        bail!("--max-bytes must be between 1 and {ABSOLUTE_CAP}");
    }
    if !is_allowed_source_url(&args.url) {
        bail!("Only Open Library HTTPS URLs are allowed");
    }
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(30))
        .user_agent("LiteraryLineage/0.1 (research metadata ingestion)")
        .redirect(reqwest::redirect::Policy::custom(|attempt| {
            if attempt.previous().len() >= 5 || !is_allowed_source_url(attempt.url().as_str()) {
                attempt.stop()
            } else {
                attempt.follow()
            }
        }))
        .build()?;
    if let Some(part_dir) = &args.partition_dir {
        let mut pw = partition::PartitionWriter::new(part_dir, args.partition_size)?;
        let content = tokio::fs::read_to_string(&args.output).await?;
        for line in content.lines().filter(|l| !l.trim().is_empty()) {
            pw.write_record(line)?;
        }
        let manifest = pw.finish()?;
        info!(
            partitions = manifest.partitions.len(),
            total = manifest.total_records,
            "wrote partitioned output"
        );
    }
    if args.resume && args.output.exists() {
        let existing_len = tokio::fs::metadata(&args.output).await?.len();
        if existing_len > 0 && existing_len < args.max_bytes {
            let mut req = client.get(&args.url);
            req = req.header("Range", format!("bytes={existing_len}-"));
            let mut resp = req.send().await?.error_for_status()?;
            if resp.status() == reqwest::StatusCode::PARTIAL_CONTENT {
                let mut file = tokio::fs::OpenOptions::new()
                    .append(true)
                    .open(&args.output)
                    .await?;
                let mut total = existing_len;
                while let Some(chunk) = resp.chunk().await? {
                    total = total.saturating_add(chunk.len() as u64);
                    if total > args.max_bytes {
                        bail!("resumed response exceeded configured byte limit");
                    }
                    file.write_all(&chunk).await?;
                }
                file.flush().await?;
                info!(bytes=total, url=%args.url, "resumed record acquired");
                return Ok(());
            }
        }
    }
    let mut response = client.get(&args.url).send().await?.error_for_status()?;
    if response
        .content_length()
        .is_some_and(|n| n > args.max_bytes)
    {
        bail!("response exceeds configured byte limit");
    }
    let mut file = File::create(&args.output)
        .await
        .context("creating output")?;
    let mut hasher = Sha256::new();
    let mut bytes = 0u64;
    while let Some(chunk) = response.chunk().await? {
        bytes = bytes.saturating_add(chunk.len() as u64);
        if bytes > args.max_bytes {
            drop(file);
            let _ = tokio::fs::remove_file(&args.output).await;
            bail!("response exceeded configured byte limit; partial file removed");
        }
        file.write_all(&chunk).await?;
        hasher.update(&chunk);
    }
    file.flush().await?;
    let body = tokio::fs::read(&args.output).await?;
    let record: serde_json::Value =
        serde_json::from_slice(&body).context("source response was not valid JSON")?;
    if !record.is_object() {
        warn!("record is valid JSON but not an object");
    }
    info!(bytes, sha256=%hex::encode(hasher.finalize()), url=%args.url, "record acquired");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::is_allowed_source_url;

    #[test]
    fn source_url_allowlist_requires_https_exact_host_and_no_userinfo() {
        assert!(is_allowed_source_url(
            "https://openlibrary.org/works/OL1W.json"
        ));
        assert!(!is_allowed_source_url(
            "http://openlibrary.org/works/OL1W.json"
        ));
        assert!(!is_allowed_source_url(
            "https://openlibrary.org.attacker.test/works/OL1W.json"
        ));
        assert!(!is_allowed_source_url(
            "https://user@openlibrary.org/works/OL1W.json"
        ));
    }
}
