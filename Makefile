.PHONY: setup doctor db-up db-down ingest-starter ingest-wikidata normalize classify-translations api web dev test test-python lint build install-database load-postgres scan-openlibrary-dump

CACHE_ROOT ?= $(CURDIR)/.cache
UV_CACHE_DIR ?= $(CACHE_ROOT)/uv
CARGO_HOME ?= $(CACHE_ROOT)/cargo
CARGO_TARGET_DIR ?= $(CACHE_ROOT)/rust-target
GO_CACHE_DIR ?= $(CACHE_ROOT)/go-build
GO_PATH_DIR ?= $(CACHE_ROOT)/go

setup:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv sync --locked
	cd frontend && pnpm install --frozen-lockfile

doctor:
	python3 scripts/doctor.py

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

ingest-starter:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run python scripts/ingest_starter.py

ingest-wikidata:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run literary-pipeline wikidata

scan-openlibrary-dump:
	@test -n "$(DUMP_PATH)" -a -n "$(DUMP_KEYS)" -a -n "$(DUMP_OUTPUT)" || (echo "Set DUMP_PATH, DUMP_KEYS, and DUMP_OUTPUT" && exit 2)
	CARGO_HOME="$(CARGO_HOME)" CARGO_TARGET_DIR="$(CARGO_TARGET_DIR)" cargo run -p literary-ingest -- --scan-dump --input "$(DUMP_PATH)" --keys-file "$(DUMP_KEYS)" --output "$(DUMP_OUTPUT)" --max-input-bytes "$${MAX_INPUT_BYTES:-100000000}" --max-output-bytes "$${MAX_OUTPUT_BYTES:-100000000}"

normalize:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run literary-pipeline normalize

classify-translations:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run literary-pipeline classify

api:
	WORKS_JSONL=$${WORKS_JSONL:-data/interim/works.jsonl} EDITIONS_JSONL=$${EDITIONS_JSONL:-data/interim/editions.jsonl} GOCACHE="$(GO_CACHE_DIR)" GOPATH="$(GO_PATH_DIR)" go run ./backend/cmd/api

web:
	cd frontend && pnpm dev

dev:
	@echo "Start the local API with 'make api' and the web app with 'make web' in separate terminals. PostgreSQL is optional."

test:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run python -m compileall -q src scripts
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run --with pytest pytest -q tests/python
	GOCACHE="$(GO_CACHE_DIR)" GOPATH="$(GO_PATH_DIR)" go test ./backend/...
	CARGO_HOME="$(CARGO_HOME)" CARGO_TARGET_DIR="$(CARGO_TARGET_DIR)" cargo test --workspace
	cd frontend && pnpm run test:exports

test-python:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run --with pytest pytest -q tests/python

lint:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run python -m compileall -q src scripts
	GOCACHE="$(GO_CACHE_DIR)" GOPATH="$(GO_PATH_DIR)" go vet ./backend/...
	CARGO_HOME="$(CARGO_HOME)" CARGO_TARGET_DIR="$(CARGO_TARGET_DIR)" cargo fmt --all -- --check
	cd frontend && pnpm exec tsc --noEmit && pnpm exec eslint .

build:
	CARGO_HOME="$(CARGO_HOME)" CARGO_TARGET_DIR="$(CARGO_TARGET_DIR)" cargo build --workspace
	mkdir -p "$(CACHE_ROOT)"
	GOCACHE="$(GO_CACHE_DIR)" GOPATH="$(GO_PATH_DIR)" go build -o "$(CACHE_ROOT)/literary-lineage-api" ./backend/cmd/api
	cd frontend && pnpm exec next build

install-database:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv sync --locked --extra database

load-postgres:
	UV_CACHE_DIR="$(UV_CACHE_DIR)" uv run --extra database literary-pipeline load-postgres
