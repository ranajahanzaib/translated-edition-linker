package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestMetricsAndExtendedEndpoints(t *testing.T) {
	api := API{
		works: []Work{
			{Source: "openlibrary", SourceID: "/works/OL1W", Title: "The Stranger"},
			{Source: "openlibrary", SourceID: "/works/OL2W", Title: "The Trial"},
		},
		editions: []Edition{
			{
				SourceID:        "/books/OL1M",
				WorkSourceID:    "/works/OL1W",
				Title:           "The Stranger",
				PublicationDate: "1946",
				Languages:       []string{"en"},
				TranslationAssessment: map[string]any{
					"confidence_category": "moderate",
				},
				TranslatorCreditCandidates: []CreditCandidate{
					{Name: "Stuart Gilbert", Method: "structured_role"},
				},
			},
		},
		snapshot: "data/interim/works.jsonl",
	}
	h := NewHandler(api)

	for _, path := range []string{
		"/metrics",
		"/api/v1/works/OL1W/expressions",
		"/api/v1/works/OL1W/lineage?max_nodes=1",
		"/api/v1/works/OL1W/timeline",
		"/api/v1/translators/gilbert",
		"/api/v1/translators/gilbert/works",
		"/api/v1/translators/gilbert/network",
		"/api/v1/languages/network",
		"/api/v1/relationships",
		"/api/v1/relationships/r1",
		"/api/v1/relationships/r1/evidence",
		"/api/v1/analytics/publications",
		"/api/v1/analytics/attribution",
		"/api/v1/analytics/confidence",
		"/api/v1/analytics/compare?ids=/works/OL1W,/works/OL2W",
		"/api/v1/ingestion/jobs",
	} {
		req := httptest.NewRequest(http.MethodGet, path, nil)
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("GET %s returned %d: %s", path, rec.Code, rec.Body.String())
		}
	}

	req := httptest.NewRequest(http.MethodGet, "/metrics", nil)
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if !strings.Contains(rec.Body.String(), "literary_lineage_works_total 2") {
		t.Fatalf("unexpected /metrics output: %s", rec.Body.String())
	}
}

func TestRateLimiterAndCursorPagination(t *testing.T) {
	rl := newRateLimiter(2, time.Minute)
	if !rl.allow("127.0.0.1") || !rl.allow("127.0.0.1") {
		t.Fatal("expected first two requests to be allowed")
	}
	if rl.allow("127.0.0.1") {
		t.Fatal("expected third request to be rate-limited")
	}

	var works []Work
	for i := 0; i < 25; i++ {
		works = append(works, Work{SourceID: "/works/OL" + string(rune('A'+i)) + "W", Title: "Work"})
	}
	h := NewHandler(API{works: works, snapshot: "snap"})

	req := httptest.NewRequest(http.MethodGet, "/api/v1/works?limit=20", nil)
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec.Code)
	}
	var page1 map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &page1); err != nil {
		t.Fatal(err)
	}
	cursor, ok := page1["next_cursor"].(string)
	if !ok || cursor == "" {
		t.Fatalf("expected next_cursor, got %v", page1["next_cursor"])
	}

	req2 := httptest.NewRequest(http.MethodGet, "/api/v1/works?limit=20&cursor="+cursor, nil)
	rec2 := httptest.NewRecorder()
	h.ServeHTTP(rec2, req2)
	var page2 map[string]any
	if err := json.Unmarshal(rec2.Body.Bytes(), &page2); err != nil {
		t.Fatal(err)
	}
	data2 := page2["data"].([]any)
	if len(data2) != 5 {
		t.Fatalf("expected 5 remaining works on page 2, got %d", len(data2))
	}
}
