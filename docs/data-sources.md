# Data sources

## Open Library

The starter ingester uses Open Library's public low-volume APIs and resolves the configured seed titles against returned work records. Exact normalized title agreement is required before fetching a bounded editions page. Each response is retained with a manifest containing its source URL, retrieval time, checksum, and byte count. The original JSON is preserved separately from normalized JSONL records.

Open Library catalog metadata is incomplete and can contain incorrect work groupings, title variants, and uncertain dates. The source's work association does not establish that all associated editions are the same expression or translation.

## Wikidata

The extractor queries only supplied Open Library identifiers in small batches, then retrieves full entity records only for the resulting work, version, and translator QIDs. The saved entity records preserve `lastrevid`, statement ranks, qualifiers, and references. Query rows and entity responses include raw-response and canonical-data checksums; the cache is resumable under one configurable byte cap (20 MB by default, 4.8 GB maximum). Transient HTTP throttling uses bounded backoff; server cooldowns longer than one minute are checkpointed for a later run. A throttled or failed request is recorded for a later run and is not treated as an empty result. Fixture tests cover the response shape and resume logic; live Wikidata service behavior depends on current service availability.

## Rights and attribution

Open Library says it does not assert new proprietary rights over material in its database, while noting that some contributions may have existing rights issues. It asks that contributions made to Open Library be released under CC0 1.0. These statements do not establish that every upstream record or associated work is free of third-party claims. See [Open Library's licensing statement](https://openlibrary.org/developers/licensing) and [data-use FAQ](https://openlibrary.org/help/faq/using).

Wikidata's structured data is released under CC0 1.0; prose in other namespaces has different terms. This project queries structured entities. See [Wikidata's licensing policy](https://www.wikidata.org/wiki/Wikidata:Licensing).

The repository's MIT license covers project code, not source records, book text, translations, or cover images. Acquired source records are excluded from version control by default. Before redistributing any snapshot, retain source identifiers and retrieval details, inspect record-level rights metadata where available, and check the source's current terms. Open Library asks API users to cache responses, identify their application, and avoid using the API as a bulk data backend; the bounded starter ingester is intended for a small research selection, not a global mirror. See its [API usage guidance](https://openlibrary.org/developers/api).
