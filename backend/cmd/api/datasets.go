package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"os"

	"github.com/go-chi/chi/v5"
)

func registerDatasetRoutes(r chi.Router, api API) {
	r.Get("/api/v1/datasets", func(w http.ResponseWriter, _ *http.Request) {
		dataset, err := readDatasetManifest(api.manifestPath)
		if err != nil {
			slog.Warn("dataset manifest unavailable", "error", err)
			write(w, 200, map[string]any{"data": []any{}, "status": "manifest_unavailable", "reason": "Configure DATASET_MANIFEST_JSON with a readable generated Open Library ingestion manifest."})
			return
		}
		write(w, 200, map[string]any{"data": []any{dataset}, "total": 1, "snapshot": api.snapshot})
	})
	r.Get("/api/v1/datasets/{datasetID}", func(w http.ResponseWriter, req *http.Request) {
		if chi.URLParam(req, "datasetID") != "openlibrary-starter" {
			write(w, http.StatusNotFound, map[string]any{"error": "dataset not found"})
			return
		}
		dataset, err := readDatasetManifest(api.manifestPath)
		if err != nil {
			write(w, http.StatusServiceUnavailable, map[string]any{"error": "dataset manifest unavailable"})
			return
		}
		write(w, 200, map[string]any{"data": dataset, "snapshot": api.snapshot})
	})
}

func readDatasetManifest(path string) (map[string]any, error) {
	if path == "" {
		return nil, os.ErrNotExist
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	hash := sha256.New()
	decoder := json.NewDecoder(io.TeeReader(file, hash))
	decoder.UseNumber()
	token, err := decoder.Token()
	if err != nil || token != json.Delim('{') {
		return nil, errors.New("manifest must be a JSON object")
	}
	source, retrievedAt := "", ""
	var totalBytes json.Number
	counts := map[string]int{}
	checksumCount, downloadedRecords, errorEntries, unresolvedSeeds := 0, 0, 0, 0
	errorExamples, unresolvedExamples := []map[string]string{}, []map[string]string{}
	for decoder.More() {
		keyToken, err := decoder.Token()
		if err != nil {
			return nil, err
		}
		key, ok := keyToken.(string)
		if !ok {
			return nil, errors.New("manifest has an invalid key")
		}
		switch key {
		case "source":
			if err := decoder.Decode(&source); err != nil {
				return nil, err
			}
		case "retrieved_at":
			if err := decoder.Decode(&retrievedAt); err != nil {
				return nil, err
			}
		case "total_bytes":
			if err := decoder.Decode(&totalBytes); err != nil {
				return nil, err
			}
		case "records":
			arrayToken, err := decoder.Token()
			if err != nil || arrayToken != json.Delim('[') {
				return nil, errors.New("manifest records must be an array")
			}
			for decoder.More() {
				var record map[string]json.RawMessage
				if err := decoder.Decode(&record); err != nil {
					return nil, err
				}
				kind := rawString(record["kind"])
				counts[kind]++
				if rawString(record["sha256"]) != "" {
					checksumCount++
				}
				switch kind {
				case "work", "edition":
					downloadedRecords++
				case "error":
					errorEntries++
					if len(errorExamples) < 25 {
						errorExamples = append(errorExamples, map[string]string{"query": rawString(record["query"]), "message": rawString(record["message"])})
					}
				case "unresolved_seed":
					unresolvedSeeds++
					if len(unresolvedExamples) < 25 {
						unresolvedExamples = append(unresolvedExamples, map[string]string{"query": rawString(record["query"]), "reason": rawString(record["reason"])})
					}
				}
			}
			if _, err := decoder.Token(); err != nil {
				return nil, err
			}
		default:
			var ignored json.RawMessage
			if err := decoder.Decode(&ignored); err != nil {
				return nil, err
			}
		}
	}
	if _, err := decoder.Token(); err != nil {
		return nil, err
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		if err == nil {
			return nil, errors.New("manifest contains trailing JSON")
		}
		return nil, err
	}
	byteCount, err := totalBytes.Int64()
	if err != nil {
		return nil, errors.New("manifest total_bytes is missing or invalid")
	}
	status := "completed"
	if errorEntries > 0 {
		status = "completed_with_errors"
	}
	return map[string]any{
		"id": "openlibrary-starter", "source": source, "source_url": "https://openlibrary.org/",
		"retrieved_at": retrievedAt, "status": status, "bytes_acquired": byteCount,
		"manifest_sha256": hex.EncodeToString(hash.Sum(nil)), "manifest_checksum_scope": "SHA-256 of the exact manifest file bytes",
		"downloaded_work_and_edition_records": downloadedRecords, "record_entries_with_checksums": checksumCount,
		"record_counts_by_kind": counts, "error_entries": errorEntries, "error_examples": errorExamples,
		"unresolved_seed_queries": unresolvedSeeds, "unresolved_seed_examples": unresolvedExamples,
		"detail_limit": 25,
		"note":         "Counts and status are read from the bounded starter ingestion manifest. At most 25 error and unresolved-seed examples are returned; all counts cover the full manifest.",
	}, nil
}

func rawString(value json.RawMessage) string {
	var result string
	_ = json.Unmarshal(value, &result)
	return result
}
