# Bounded metadata ingestion

The Rust record fetcher retrieves one Open Library JSON record over HTTPS. It accepts only `openlibrary.org`, uses a request timeout and descriptive User-Agent, streams chunks to disk, and deletes partial output if the configured limit is exceeded. Its default maximum is 10 MB and hard maximum is 4.8 GB, leaving headroom below the project's 5 GB ceiling. It does not fetch dumps or follow arbitrary source URLs.

Run `cargo run -p literary-ingest -- --output data/raw/work.json`. Use `--url` for a specific Open Library record and `--max-bytes` to set a smaller bound. No dataset acquisition occurs during build. The starter list is candidate identifiers only; resolve and validate every identifier against the source before using it. No translation relationship is implied by its presence.

### Scan an already-local dump

Open Library dump files use one tab-separated record per line, with the complete record JSON in column five. `--scan-dump` streams an existing gzip dump and extracts only exact identifiers from a newline-delimited keys file. It does not download files. It hashes the compressed input, applies a compressed-input cap (default 100 MB, maximum 4.8 GB), bounds each decompressed line (default 4 MiB, maximum 16 MiB), bounds the output (default 100 MB, maximum 4.8 GB), reports malformed and oversized rows, and atomically promotes the JSONL output after a complete scan. At most one million requested identifiers and 100 MB of key-list input are accepted. The [official Open Library dump guide](https://openlibrary.org/developers/dumps) lists the Editions dump at about 9.2 GB; that file exceeds this scanner's input cap and is not downloaded by this project.

```sh
make scan-openlibrary-dump DUMP_PATH=/path/to/ol_dump_works_latest.txt.gz DUMP_KEYS=configs/starter-corpus/works.txt DUMP_OUTPUT=data/interim/selected-works.jsonl
```

`MAX_INPUT_BYTES` and `MAX_OUTPUT_BYTES` can lower the defaults. Duplicate selected records keep the first valid row and are counted; the report lists requested keys with no valid matching record. This bounded scanner is not a full-dump normalization pipeline or resumable ingestion-job manager.

## Local processing commands

After acquiring a bounded starter corpus, normalize records with `uv run literary-pipeline normalize`. The output is JSONL and retains each source identifier and manifest path. Edition rows include a source-only translation evidence assessment. A `translation_of` string becomes a provisional candidate assessment and never a confirmed graph edge. Build a graph summary with `uv run literary-pipeline graph`; only explicitly supplied relationships with non-empty evidence are added as edges. A record set with works but no relationship evidence correctly reports zero edges.

Run the focused processing checks with `make test-python`. The small Python dependencies and test tools are software packages, not bibliographic dataset downloads.

## Wikidata availability

Targeted extraction is available through `uv run literary-pipeline wikidata`. It queries only supplied Open Library work identifiers in batches of at most ten, then fetches full Wikidata entity records only for the discovered work, version, and translator QIDs. The entity JSON retains revisions, ranks, qualifiers, and references. Query rows and entity records include checksums for the raw response and canonical parsed data. Responses are byte-limited together under the configured acquisition cap (20 MB by default and 4.8 GB maximum), cached, and checkpointed by query/entity version and identifier. Transient rate limits receive bounded exponential backoff; a `Retry-After` longer than one minute defers that batch to a later run instead of retrying early. Persistent failures are recorded and are not treated as empty results. No Wikidata dump is downloaded.

## Edition records

The starter command resolves only exact normalized work-title matches. For each resolved work it requests a bounded `editions.json` page (`--edition-limit`, maximum 100), stores each edition record separately, and counts both page responses and stored records against `--max-total-bytes`. Normalization writes `editions.jsonl` independently from `works.jsonl`. Translator contributions and the source's `translation_of`/`translated_from` fields remain edition metadata; an untyped title field does not establish a confirmed relationship.

## PostgreSQL persistence

Apply the SQL migrations with a fresh local database, install the optional driver with `make install-database`, set `DATABASE_URL`, then run `make load-postgres`. The loader stores the dataset snapshot, ingestion job, immutable raw records, source entities, normalized works, edition-to-work links, unresolved edition-expression candidates, languages, source-attributed translator-credit candidates, and snapshot-scoped classification results. Accepted local review decisions are stored separately in the append-only review file and are not synchronized to PostgreSQL in this release. Upserts and uniqueness constraints make record writes repeatable. PostgreSQL runtime behavior requires an available PostgreSQL service; the loader is not exercised by the local unit suite when that service is absent.
