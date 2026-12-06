# Data quality

Starter ingestion records request counts, retrieved bytes, checksums, timestamps, and errors in its manifest. The normalization pipeline reports malformed or unresolved records rather than silently replacing them. JSONL outputs preserve source IDs and source metadata needed for audit.

The current corpus is small and intentionally bounded. It is not representative of worldwide publishing or translation activity. Missing language codes, dates, or translator credits describe catalog coverage, not necessarily the publication itself. The quality endpoint and dashboard report normalized field presence, language-code counts, and extracted credit-mention totals. They do not compare snapshots or report manifest checksums, invalid ISBNs, rejected-record counts, or ingestion-job logs.

The `/quality` API endpoint and Dataset Quality page summarize normalized work and edition field presence, language-code counts, and the number of extracted translator-credit mentions. These are field-presence measures. No extracted credit candidate does not prove that a publication lacked translator attribution. The page also reads the bounded starter ingestion manifest through `/api/v1/datasets`, displaying retrieval time, acquired byte count, manifest checksum, record counts, failed requests, and unresolved seed searches. It does not report ISBN validation, rejected-record details, or ingestion-job logs.

Check the manifest, raw response, and normalized record before interpreting a field. Re-run ingestion only within the configured byte budget; the default total acquisition cap is 100 MB and the enforced maximum is 4.8 GB.
