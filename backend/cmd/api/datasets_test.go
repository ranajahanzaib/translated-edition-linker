package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestDatasetManifestReportsSnapshotCountsChecksumsAndBoundedExamples(t *testing.T) {
	path := filepath.Join(t.TempDir(), "manifest.json")
	content := `{"source":"Open Library","retrieved_at":"2026-12-05T00:00:00Z","total_bytes":4096,"records":[{"kind":"work","sha256":"abc"},{"kind":"edition","sha256":"def"},{"kind":"error","query":"seed","message":"request failed"},{"kind":"unresolved_seed","query":"other","reason":"no exact title"}]}`
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
	got, err := readDatasetManifest(path)
	if err != nil {
		t.Fatal(err)
	}
	if got["status"] != "completed_with_errors" || got["bytes_acquired"] != int64(4096) || got["downloaded_work_and_edition_records"] != 2 || got["record_entries_with_checksums"] != 2 {
		t.Fatalf("unexpected manifest summary: %+v", got)
	}
	if got["manifest_sha256"] == "" || got["error_entries"] != 1 || got["unresolved_seed_queries"] != 1 {
		t.Fatalf("manifest provenance missing: %+v", got)
	}
}

func TestDatasetManifestAndDetailRoutesHandleUnavailableAndUnknownIDs(t *testing.T) {
	api := API{manifestPath: filepath.Join(t.TempDir(), "missing.json")}
	h := NewHandler(api)
	w := httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/datasets", nil))
	if w.Code != 200 {
		t.Fatalf("list status=%d", w.Code)
	}
	var list struct {
		Status string `json:"status"`
		Data   []any  `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &list); err != nil {
		t.Fatal(err)
	}
	if list.Status != "manifest_unavailable" || len(list.Data) != 0 {
		t.Fatalf("unavailable manifest was hidden: %+v", list)
	}
	w = httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/datasets/unknown", nil))
	if w.Code != 404 {
		t.Fatalf("unknown ID status=%d", w.Code)
	}
	w = httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/datasets/openlibrary-starter", nil))
	if w.Code != 503 {
		t.Fatalf("missing details status=%d", w.Code)
	}
}

func TestDatasetManifestRejectsMalformedJSON(t *testing.T) {
	path := filepath.Join(t.TempDir(), "manifest.json")
	if err := os.WriteFile(path, []byte("[]"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := readDatasetManifest(path); err == nil {
		t.Fatal("expected malformed manifest to fail")
	}
}
