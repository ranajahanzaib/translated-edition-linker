# Deployment

The repository currently supports local development and a Docker Compose PostgreSQL service. It is not ready for public production deployment: the API reads local JSONL files, the review workflow uses one local bearer token and an append-only file rather than user accounts, and operational monitoring and backup automation are not configured.

The API listens on `127.0.0.1:8080` by default. Docker Compose publishes PostgreSQL on `127.0.0.1:5432`; neither service is exposed to other network interfaces by the default local configuration.

For local use, install Rust, Python with `uv`, Go, Node.js with `pnpm`, and Docker if PostgreSQL persistence is needed. Copy `.env.example` to `.env` and use only local development values. Run `make ingest-starter`, `make normalize`, then start the API and frontend. The starter ingester's default total byte cap is 100 MB; its hard maximum is 4.8 GB.

Before deployment, add authentication and authorization for mutations, restrict allowed browser origins, configure TLS and secret storage, document backups and restore procedures, run migrations against a disposable database, and validate logging, rate limits, export bounds, dependency policies, and source-data redistribution terms.
