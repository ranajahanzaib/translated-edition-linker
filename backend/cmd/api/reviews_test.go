package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

func reviewFixture(path, token string) API {
	return API{
		snapshot: "fixture-snapshot",
		works: []Work{
			{SourceID: "/works/OL1W", Title: "Original Story"},
			{SourceID: "/works/OL2W", Title: "Translated Story"},
			{SourceID: "/works/OL3W", Title: "Translated Story!"},
		},
		editions: []Edition{
			{SourceID: "/books/OL1M", WorkSourceID: "/works/OL2W", Title: "Translated Story", Languages: []string{"en"}, TranslationOf: "Original Story", TranslationAssessment: map[string]any{"label": "possible_translation", "confidence": 40, "review_status": "needs_review"}},
			{SourceID: "/books/OL2M", WorkSourceID: "/works/OL1W", Title: "Original Story", Languages: []string{"en"}, TranslationOf: "Original Story"},
			{SourceID: "/books/OL3M", WorkSourceID: "/works/OL1W", Title: "Ambiguous target", Languages: []string{"fr"}, TranslationOf: "Translated Story"},
		},
		reviewPath:  path,
		reviewToken: token,
	}
}

func TestReviewQueueOnlyIncludesUniqueNonSelfTitleCandidates(t *testing.T) {
	api := reviewFixture("", "")
	candidates := api.reviewCandidates()
	if len(candidates) != 1 {
		t.Fatalf("candidate count = %d, want 1: %+v", len(candidates), candidates)
	}
	got := candidates[0]
	if got.EditionID != "/books/OL1M" || got.TargetWorkID != "/works/OL1W" || got.Assertion != "Original Story" || got.ID != reviewCandidateID(got.EditionID, got.TargetWorkID) {
		t.Fatalf("unexpected review candidate: %+v", got)
	}
	if got.TranslationAssessment["label"] != "possible_translation" || got.TranslationAssessment["confidence"] != 40 {
		t.Fatalf("source assessment missing from review candidate: %+v", got.TranslationAssessment)
	}
}

func TestReviewDecisionRequiresConfiguredStorageAndBearerToken(t *testing.T) {
	api := reviewFixture("", "")
	candidateID := reviewCandidateID("/books/OL1M", "/works/OL1W")
	for _, tc := range []struct {
		name   string
		api    API
		token  string
		status int
	}{
		{name: "unconfigured", api: api, token: "", status: 503},
		{name: "configured without token", api: reviewFixture(filepath.Join(t.TempDir(), "reviews.jsonl"), "secret-value"), token: "", status: 401},
		{name: "wrong token", api: reviewFixture(filepath.Join(t.TempDir(), "reviews.jsonl"), "secret-value"), token: "wrong", status: 401},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := httptest.NewRequest("POST", "/api/v1/reviews/"+candidateID+"/decision", strings.NewReader(`{"action":"accept","reason":"Source checked"}`))
			if tc.token != "" {
				req.Header.Set("Authorization", "Bearer "+tc.token)
			}
			w := httptest.NewRecorder()
			NewHandler(tc.api).ServeHTTP(w, req)
			if w.Code != tc.status {
				t.Fatalf("status=%d want=%d body=%s", w.Code, tc.status, w.Body.String())
			}
		})
	}
}

func TestReviewDecisionAppendsHistoryAndAppearsInReviewedQueue(t *testing.T) {
	path := filepath.Join(t.TempDir(), "nested", "reviews.jsonl")
	api := reviewFixture(path, "test-review-token")
	candidateID := reviewCandidateID("/books/OL1M", "/works/OL1W")
	for _, action := range []string{"accept", "mark_unresolved"} {
		body, _ := json.Marshal(ReviewDecisionRequest{Action: action, Reason: "Reviewed source evidence"})
		req := httptest.NewRequest("POST", "/api/v1/reviews/"+candidateID+"/decision", strings.NewReader(string(body)))
		req.Header.Set("Authorization", "Bearer test-review-token")
		w := httptest.NewRecorder()
		NewHandler(api).ServeHTTP(w, req)
		if w.Code != 201 {
			t.Fatalf("decision %s status=%d body=%s", action, w.Code, w.Body.String())
		}
	}

	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Errorf("review history permissions = %o, want 600", info.Mode().Perm())
	}
	decisions, err := loadReviewDecisions(path)
	if err != nil || len(decisions) != 2 {
		t.Fatalf("history = %d decisions, err=%v", len(decisions), err)
	}

	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/reviews?status=reviewed", nil))
	if w.Code != 200 {
		t.Fatalf("review queue status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Data []ReviewCandidate `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if len(got.Data) != 1 || got.Data[0].HistoryCount != 2 || got.Data[0].LatestDecision == nil || got.Data[0].LatestDecision.Action != "mark_unresolved" {
		t.Fatalf("unexpected reviewed queue: %+v", got)
	}
}

func TestReviewedExpressionGroupsRequireExplicitMatchingWorkAndLanguages(t *testing.T) {
	path := filepath.Join(t.TempDir(), "reviews.jsonl")
	api := reviewFixture(path, "expression-token")
	api.editions = append(api.editions,
		Edition{SourceID: "/books/OL4M", WorkSourceID: "/works/OL2W", Title: "Another translation", Languages: []string{"en"}, TranslationOf: "Original Story"},
		Edition{SourceID: "/books/OL5M", WorkSourceID: "/works/OL2W", Title: "Traduction", Languages: []string{"fr"}, TranslationOf: "Original Story"},
	)
	h := NewHandler(api)
	submit := func(candidateID string, body string) *httptest.ResponseRecorder {
		req := httptest.NewRequest("POST", "/api/v1/reviews/"+candidateID+"/decision", strings.NewReader(body))
		req.Header.Set("Authorization", "Bearer expression-token")
		response := httptest.NewRecorder()
		h.ServeHTTP(response, req)
		return response
	}
	firstCandidate := reviewCandidateID("/books/OL1M", "/works/OL1W")
	first := submit(firstCandidate, `{"action":"accept","reason":"Verified source relationship"}`)
	if first.Code != 201 {
		t.Fatalf("first decision status=%d body=%s", first.Code, first.Body.String())
	}
	var firstResult struct {
		Data ReviewDecision `json:"data"`
	}
	if err := json.Unmarshal(first.Body.Bytes(), &firstResult); err != nil {
		t.Fatal(err)
	}
	if !validUUID(firstResult.Data.ExpressionID) {
		t.Fatalf("accept did not create an expression ID: %+v", firstResult.Data)
	}

	secondCandidate := reviewCandidateID("/books/OL4M", "/works/OL1W")
	grouped := submit(secondCandidate, `{"action":"accept","expression_id":"`+firstResult.Data.ExpressionID+`","reason":"Same translation text checked"}`)
	if grouped.Code != 201 {
		t.Fatalf("same-language grouping status=%d body=%s", grouped.Code, grouped.Body.String())
	}
	wrongLanguage := submit(reviewCandidateID("/books/OL5M", "/works/OL1W"), `{"action":"accept","expression_id":"`+firstResult.Data.ExpressionID+`","reason":"Different language checked"}`)
	if wrongLanguage.Code != 400 {
		t.Fatalf("cross-language grouping status=%d body=%s, want 400", wrongLanguage.Code, wrongLanguage.Body.String())
	}

	response := httptest.NewRecorder()
	h.ServeHTTP(response, httptest.NewRequest("GET", "/api/v1/expressions?work_id=%2Fworks%2FOL1W", nil))
	if response.Code != 200 {
		t.Fatalf("expression list status=%d body=%s", response.Code, response.Body.String())
	}
	var listed struct {
		Data []ExpressionGroup `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &listed); err != nil {
		t.Fatal(err)
	}
	if len(listed.Data) != 1 || listed.Data[0].ID != firstResult.Data.ExpressionID || len(listed.Data[0].EditionIDs) != 2 || listed.Data[0].Languages[0] != "en" {
		t.Fatalf("unexpected reviewed expression group: %+v", listed.Data)
	}
}

func TestReviewDecisionRejectsInvalidActionsAndReclassificationShape(t *testing.T) {
	api := reviewFixture(filepath.Join(t.TempDir(), "reviews.jsonl"), "test-review-token")
	candidateID := reviewCandidateID("/books/OL1M", "/works/OL1W")
	for _, body := range []string{
		`{"action":"invent","reason":"Evidence checked"}`,
		`{"action":"accept","reason":"ok"}`,
		`{"action":"reclassify","reason":"Evidence checked"}`,
		`{"action":"reject","relationship":"revision","reason":"Evidence checked"}`,
		`{"action":"accept","reason":"Evidence checked","unexpected":true}`,
	} {
		req := httptest.NewRequest("POST", "/api/v1/reviews/"+candidateID+"/decision", strings.NewReader(body))
		req.Header.Set("Authorization", "Bearer test-review-token")
		w := httptest.NewRecorder()
		NewHandler(api).ServeHTTP(w, req)
		if w.Code != 400 {
			t.Errorf("body %s status=%d want=400", body, w.Code)
		}
	}
}

func TestReviewQueueBoundsAndRejectsUnknownStatus(t *testing.T) {
	h := NewHandler(reviewFixture("", ""))
	for _, path := range []string{"/api/v1/reviews?status=unknown", "/api/v1/reviews?limit=501", "/api/v1/reviews?limit=0", "/api/v1/reviews?offset=-1", "/api/v1/reviews?offset=10001", "/api/v1/reviews?offset=2"} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if w.Code != 400 {
			t.Errorf("%s status=%d want=400", path, w.Code)
		}
	}
}

func TestReviewQueuePaginatesDeterministically(t *testing.T) {
	api := reviewFixture("", "")
	api.works = append(api.works, Work{SourceID: "/works/OL4W", Title: "Another Source"})
	api.editions = append(api.editions, Edition{SourceID: "/books/OL4M", WorkSourceID: "/works/OL2W", Title: "Second translation", TranslationOf: "Another Source"})
	h := NewHandler(api)
	for offset := 0; offset < 2; offset++ {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/reviews?limit=1&offset="+strconv.Itoa(offset), nil))
		if w.Code != 200 {
			t.Fatalf("offset %d status=%d body=%s", offset, w.Code, w.Body.String())
		}
		var got struct {
			Data       []ReviewCandidate `json:"data"`
			Total      int               `json:"total"`
			NextOffset *int              `json:"next_offset"`
		}
		if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
			t.Fatal(err)
		}
		if got.Total != 2 || len(got.Data) != 1 {
			t.Fatalf("offset %d returned total=%d rows=%d", offset, got.Total, len(got.Data))
		}
		if offset == 0 && (got.NextOffset == nil || *got.NextOffset != 1) {
			t.Fatalf("first page next offset = %v, want 1", got.NextOffset)
		}
		if offset == 1 && got.NextOffset != nil {
			t.Fatalf("last page has next offset %v", *got.NextOffset)
		}
	}
}

func TestAcceptedReviewAppearsInGraphEvidenceAndOverview(t *testing.T) {
	api := reviewFixture("", "")
	api.reviewDecisions = []ReviewDecision{{
		CandidateID:  reviewCandidateID("/books/OL1M", "/works/OL1W"),
		ExpressionID: "123e4567-e89b-42d3-a456-426614174000",
		Action:       "accept",
		Reason:       "Source evidence reviewed independently",
		Reviewer:     "authenticated_local_reviewer",
		CreatedAt:    time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC),
	}}
	h := NewHandler(api)

	graphResponse := httptest.NewRecorder()
	h.ServeHTTP(graphResponse, httptest.NewRequest("GET", "/api/v1/graph?limit=10", nil))
	if graphResponse.Code != 200 {
		t.Fatalf("graph status=%d body=%s", graphResponse.Code, graphResponse.Body.String())
	}
	var graph struct {
		Nodes []GraphNode `json:"nodes"`
		Edges []GraphEdge `json:"edges"`
	}
	if err := json.Unmarshal(graphResponse.Body.Bytes(), &graph); err != nil {
		t.Fatal(err)
	}
	var reviewed *GraphEdge
	for i := range graph.Edges {
		if graph.Edges[i].Relationship == "RELATED_VERSION_OF" && graph.Edges[i].Source == "/books/OL1M" && graph.Edges[i].Target == "/works/OL1W" {
			reviewed = &graph.Edges[i]
			break
		}
	}
	if reviewed == nil || reviewed.Status != "reviewed_source_assertion" || len(reviewed.Evidence) != 2 || reviewed.Evidence[1]["reason"] != "Source evidence reviewed independently" {
		t.Fatalf("accepted edge missing review status/evidence: %+v", reviewed)
	}
	if len(graph.Nodes) != 7 {
		t.Fatalf("graph has %d nodes, want work, edition, and expression entities: %+v", len(graph.Nodes), graph.Nodes)
	}
	foundEditionOfExpression, foundExpressionOfWork := false, false
	for _, edge := range graph.Edges {
		if edge.Relationship == "EDITION_OF" && edge.Source == "/books/OL1M" && edge.Target == "expression:123e4567-e89b-42d3-a456-426614174000" {
			foundEditionOfExpression = true
		}
		if edge.Relationship == "EXPRESSION_OF" && edge.Source == "expression:123e4567-e89b-42d3-a456-426614174000" && edge.Target == "/works/OL1W" {
			foundExpressionOfWork = true
		}
	}
	if !foundEditionOfExpression || !foundExpressionOfWork {
		t.Fatalf("reviewed expression membership is incomplete: %+v", graph.Edges)
	}

	overviewResponse := httptest.NewRecorder()
	h.ServeHTTP(overviewResponse, httptest.NewRequest("GET", "/api/v1/overview", nil))
	var overview struct {
		Data map[string]any `json:"data"`
	}
	if err := json.Unmarshal(overviewResponse.Body.Bytes(), &overview); err != nil {
		t.Fatal(err)
	}
	if overview.Data["confirmed_translation_links"] != float64(1) {
		t.Fatalf("confirmed translation count = %v, want 1", overview.Data["confirmed_translation_links"])
	}
}
