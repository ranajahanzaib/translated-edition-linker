# Literary Lineage

Discover how literature travels across languages. Literary Lineage is an open research prototype for exploring bibliographic records, source-linked editions, translator-credit candidates, and uncertain relationship evidence.

![Literary Lineage overview dashboard](docs/screenshots/overview.png)

## The problem it solves

Bibliographic catalogs such as Open Library hold rich edition and translation clues, but those fields are often incomplete, inconsistently formatted, or conflated with unverified catalog groupings. Literary Lineage separates raw source records from heuristic assessments and human review decisions so researchers and developers can inspect:

- Which editions are linked to a work in the source catalog, without treating catalog membership as proof of translation.
- Which translation assertions, translator-credit mentions, and language-pair records exist in the snapshot, alongside their exact source evidence.
- Which candidate links have been reviewed by a human curator in an append-only local review queue.

## Key features

- **Bounded ingestion (Rust)**: Starter Open Library ingestion with source manifests, SHA-256 checksums, and configurable byte caps, plus a streaming scanner for local gzip dumps.
- **Normalization & conservative heuristics (Python)**: Work and edition normalization preserving source identifiers, language values, dates, and translation fields; snapshot-local translation evidence assessments (explicitly marked as unvalidated heuristics); conservative translator-credit candidates with recorded source evidence; and targeted Wikidata lookup by Open Library IDs.
- **HTTP API & exports (Go)**: Endpoints for work search, edition browsing, language-code summaries, translator candidates, source-declared language pairs, dataset quality profiles, bounded relationship graphs, and formula-safe CSV/JSON exports.
- **Interactive research UI (Next.js + Cytoscape)**: Work details, interactive Cytoscape lineage graph with GraphML/GEXF/JSON/CSV/PNG exports, paginated edition and translator-credit explorers, source-declared language-pair exploration, publication timeline, shareable 2–4 work comparisons, dataset quality reporting, and a token-protected local review queue.
- **Optional PostgreSQL persistence**: Schema and loader for snapshots, raw records, works, editions, unresolved expression candidates, language associations, and credit candidates.

> [!NOTE]
> The starter corpus is a small Open Library sample. Editions associated with a work are not counted as translations. Translation title assertions remain review candidates rather than confirmed translation links, and edition scores are unvalidated heuristics rather than probabilities. Language totals count edition records, and the language-pair explorer uses records that declare both source and publication languages as unconfirmed candidates.

## Screenshots

### Interactive Lineage Explorer

Explore catalog associations, reviewed expressions, and unverified relationship candidates in an interactive Cytoscape graph with layout switching, search filtering, node/edge evidence inspection, and JSON/CSV/GraphML/GEXF/PNG exports.

![Interactive Cytoscape lineage graph](docs/screenshots/lineage-graph.png)

### Language Pairs & Publication Timeline

Inspect edition records that declare both a source language and a publication language on the same record, or browse dated edition records across the snapshot with source date precision preserved.

| Language-pair exploration                                              | Publication timeline                                   |
| ---------------------------------------------------------------------- | ------------------------------------------------------ |
| ![Source-declared language pairs](docs/screenshots/language-pairs.png) | ![Publication timeline](docs/screenshots/timeline.png) |

### Work Comparison & Edition Explorer

Compare two to four works side by side via shareable URLs, and filter or export paginated edition records with translator-credit candidates and Open Library source links.

| Compare works                                                     | Edition explorer                                                      |
| ----------------------------------------------------------------- | --------------------------------------------------------------------- |
| ![Compare works side by side](docs/screenshots/compare-works.png) | ![Paginated edition explorer](docs/screenshots/editions-explorer.png) |

### Translator Credits & Dataset Quality

Review unresolved source-attributed translator mentions alongside ingestion manifest checksums, byte counts, and field-level coverage profiles.

| Translator credit candidates                                      | Dataset quality profile                                          |
| ----------------------------------------------------------------- | ---------------------------------------------------------------- |
| ![Translator credit candidates](docs/screenshots/translators.png) | ![Dataset quality profile](docs/screenshots/quality-profile.png) |

## Architecture

| Component | Stack                                          | Role                                                                                        |
| --------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------- |
| Ingester  | Rust (`crates/`)                               | Bounded Open Library starter ingestion and local gzip dump scanning                         |
| Pipeline  | Python (`src/`, `scripts/`)                    | Normalization, heuristic classification, translator extraction, Wikidata lookup, DB loading |
| API       | Go (`backend/cmd/api/`)                        | JSONL- or Postgres-backed REST API, graph builder, review queue, CSV/JSON exports           |
| Web UI    | Next.js / TypeScript / Cytoscape (`frontend/`) | Multi-view research workspace and graph/table exports                                       |
| Storage   | JSONL (`data/`) / PostgreSQL (`database/`)     | Snapshot manifests, normalized records, append-only review decisions                        |

## Requirements

Install Rust, Python 3.11 or later with `uv`, Go, Node.js with `pnpm`, and Docker Compose if PostgreSQL persistence is needed.

## Run locally

```sh
make doctor
make setup
make ingest-starter
make normalize
```

Start the API and web app in separate terminals:

```sh
make api
make web
```

The web app uses `http://localhost:8080` for the API by default. Set `NEXT_PUBLIC_API_URL` at build time (or when running `next dev`) and `API_ADDR` for the Go server to use another local API address. The starter ingester defaults to a 100 MB total-source cap and refuses configurations above 4.8 GB, leaving headroom below the 5 GB dataset limit. No dataset is downloaded by setup, tests, or builds. The separate dump scanner reads only an already-local gzip file and extracts caller-specified identifiers under the same 4.8 GB cap.

For local PostgreSQL persistence, copy `.env.example` to `.env`, set a local password, then run `make db-up`, `make install-database`, and `make load-postgres`. The database is not required to run the JSONL-backed API.

## Checks

```sh
make test
make lint
make build
```

The checks use local code and small fixtures; they do not acquire bibliographic datasets. Frontend dependency installation uses the committed `frontend/pnpm-lock.yaml` and release-age-safe overrides in `frontend/pnpm-workspace.yaml`.

## Data and research limits

Open Library metadata may be incomplete or incorrectly grouped. A catalog edition-to-work link does not prove that records share an expression. Source translator mentions are candidates, not verified person identities. Missing catalog metadata does not prove that a publication lacked a translator credit. Wikidata extraction is restricted to supplied identifiers and may be delayed by service rate limits.

The application is not a production service. The review workflow uses one local bearer token and append-only JSONL history; it supports reviewer-created expression identities but has no user accounts, collaboration controls, or manually reviewed evaluation benchmark. Original expressions and indirect translation paths remain unresolved. Full-corpus exports and production deployment controls are also unavailable. See [the review guide](docs/review-workflow.md), [the bibliographic model](docs/bibliographic-model.md), [the limitations](docs/limitations.md), [the data-source guide](docs/data-sources.md), and [the API reference](docs/api.md).

## Documentation

- [Architecture](docs/architecture.md)
- [Bibliographic model](docs/bibliographic-model.md)
- [Ingestion](docs/ingestion.md)
- [Entity resolution](docs/entity-resolution.md)
- [Translation classification](docs/translation-classification.md)
- [Translator extraction](docs/translator-extraction.md)
- [Confidence and evidence](docs/confidence-framework.md)
- [Graph analysis](docs/graph-analysis.md)
- [Evaluation](docs/evaluation.md)
- [Data quality](docs/data-quality.md)
- [Deployment](docs/deployment.md)
- [OpenAPI specification](docs/api/openapi.yaml)

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidance, the [Code of Conduct](CODE_OF_CONDUCT.md) for community standards, and the [Security Policy](.github/SECURITY.md) for private vulnerability reports. Source metadata terms and licenses do not grant rights to book text, translations, or cover images.

## License & Custom Work

[![Hire me](https://img.shields.io/badge/Open%20to%20work-work%40withrana.com-brightgreen)](mailto:work@withrana.com) [![LinkedIn](https://img.shields.io/badge/LinkedIn-workwithrana-0A66C2?style=flat&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/workwithrana)
[![Upwork](https://img.shields.io/badge/Upwork-Hire%20Me-14A800?style=flat&logo=upwork&logoColor=white)](https://www.upwork.com/freelancers/~01bbcf6edb91a8df5f)
[![Contra](https://img.shields.io/badge/Contra-Hire%20Me-000000?style=flat)](https://contra.com/ranajahanzaib/)

**License:** MIT, see [LICENSE](LICENSE). Free for personal, academic, and commercial use.

**Author:** Rana Jahanzaib

**Need this built for your stack?** Email me what you're working on: work@withrana.com
