package main

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestWorksFiltersAndPaginates(t *testing.T) {
	api := API{snapshot: "fixture", works: []Work{{SourceID: "/works/OL1W", Title: "The Stranger"}, {SourceID: "/works/OL2W", Title: "Don Quixote"}}}
	h := NewHandler(api)
	r := httptest.NewRequest("GET", "/api/v1/works?q=don&limit=20", nil)
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	if w.Code != 200 {
		t.Fatalf("status=%d", w.Code)
	}
	var got struct {
		Data  []Work `json:"data"`
		Total int    `json:"total"`
	}
	if e := json.Unmarshal(w.Body.Bytes(), &got); e != nil {
		t.Fatal(e)
	}
	if got.Total != 1 || got.Data[0].Title != "Don Quixote" {
		t.Fatalf("unexpected results: %+v", got)
	}
}
func TestWorksRejectsUnsupportedLimit(t *testing.T) {
	h := NewHandler(API{})
	w := httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/works?limit=5000", nil))
	if w.Code != 400 {
		t.Fatalf("status=%d", w.Code)
	}
}
func TestReadyDistinguishesMissingCorpus(t *testing.T) {
	h := NewHandler(API{})
	w := httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest("GET", "/ready", nil))
	if w.Code != 503 {
		t.Fatalf("status=%d", w.Code)
	}
}

func TestDefaultAPIAddressIsLoopbackOnly(t *testing.T) {
	if got := defaultAPIAddr; got != "127.0.0.1:8080" {
		t.Fatalf("default API address = %q", got)
	}
}

func TestAttributionExportPreservesEvidenceAndUnresolvedStatus(t *testing.T) {
	api := API{snapshot: "starter-v1", works: []Work{{SourceID: "/works/OL1W", Title: "The Work"}}, editions: []Edition{{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Title: "English edition", TranslatorCreditCandidates: []CreditCandidate{{Name: "Ada Translator", Method: "contribution_role", Confidence: "low", Evidence: map[string]any{"field": "contributions"}}}}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/exports/attribution?format=json", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Data     []attributionExportRow `json:"data"`
		Snapshot string                 `json:"snapshot"`
		Method   string                 `json:"methodology_version"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.Snapshot != "starter-v1" || got.Method != "source-credit-candidates-v1" || len(got.Data) != 1 {
		t.Fatalf("unexpected export: %+v", got)
	}
	if got.Data[0].WorkTitle != "The Work" || got.Data[0].Status != "unresolved_source_attributed_candidate" || got.Data[0].Evidence["field"] != "contributions" {
		t.Fatalf("provenance or uncertainty missing: %+v", got.Data[0])
	}
}

func TestTimelineExportPreservesSourceDatePrecisionAndLimits(t *testing.T) {
	api := API{snapshot: "snapshot", editions: []Edition{{SourceID: "/books/OL1M", Title: "Exact", PublicationDate: "2001-03-04"}, {SourceID: "/books/OL2M", Title: "Approximate", PublicationDate: "ca. 1998"}, {SourceID: "/books/OL3M", Title: "Unknown"}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/exports/timeline?format=json&limit=2", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Data      []timelineExportRow `json:"data"`
		Total     int                 `json:"total"`
		Truncated bool                `json:"truncated"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.Total != 3 || !got.Truncated || len(got.Data) != 2 {
		t.Fatalf("unexpected bounded export: %+v", got)
	}
	if got.Data[0].DatePrecision != "approximate_year" || got.Data[1].DatePrecision != "day" {
		t.Fatalf("date precision lost: %+v", got.Data)
	}
}

func TestAnalyticsExportsRejectUnsafeFormat(t *testing.T) {
	w := httptest.NewRecorder()
	NewHandler(API{}).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/exports/attribution?format=html", nil))
	if w.Code != 400 {
		t.Fatalf("status=%d", w.Code)
	}
}

func TestTimelineDatePrecisionRecognizesNamedAndApproximateDates(t *testing.T) {
	for value, want := range map[string]string{
		"1845": "year", "2016-07": "month", "2016-03-08": "day", "Aug 25, 2010": "day", "January 18, 1994": "day", "ca. 1998": "approximate_year", "late nineteenth century": "unparsed_source_value", "copyright 1998": "unparsed_source_value",
	} {
		if got := sourceDatePrecision(value); got != want {
			t.Errorf("sourceDatePrecision(%q)=%q, want %q", value, got, want)
		}
	}
	if got := sourceYear("Aug 25, 2010"); got != 2010 {
		t.Errorf("sourceYear(named date)=%d, want 2010", got)
	}
}

func TestWorkTranslationsListsOnlyCandidatesPointingAtThatWork(t *testing.T) {
	api := reviewFixture("", "")
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/works/OL1W/translations", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Data     []ReviewCandidate `json:"data"`
		Snapshot string            `json:"snapshot"`
		Total    int               `json:"total"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.Total != 1 || len(got.Data) != 1 || got.Data[0].TargetWorkID != "/works/OL1W" || got.Snapshot != "fixture-snapshot" {
		t.Fatalf("unexpected candidate set: %+v", got)
	}
	w = httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/works/OL999W/translations", nil))
	if w.Code != 404 {
		t.Fatalf("unknown work status=%d", w.Code)
	}
}

func TestOverviewSeparatesSourceAssociationsFromTranslationCandidates(t *testing.T) {
	api := API{
		snapshot: "fixture",
		works:    []Work{{SourceID: "/works/OL1W", Title: "A Work"}},
		editions: []Edition{
			{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Languages: []string{"en", "fr"}, TranslationOf: "A Work", TranslatorCreditCandidates: []CreditCandidate{{Name: "Translator, Ada"}}},
			{SourceID: "/books/OL2M", WorkSourceID: "/works/OL1W", Languages: []string{"fr"}},
			{SourceID: "/books/OL3M", Languages: []string{"de"}, TranslationOf: "  "},
		},
	}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/overview", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d", w.Code)
	}
	var got struct {
		Data map[string]any `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	for key, want := range map[string]float64{"works": 1, "editions": 3, "edition_of_associations": 2, "translation_field_candidates": 1, "translator_credit_candidates": 1, "represented_language_codes": 3, "confirmed_translation_links": 0} {
		if got.Data[key] != want {
			t.Errorf("%s = %v, want %v", key, got.Data[key], want)
		}
	}
	if !strings.Contains(got.Data["note"].(string), "human decisions") {
		t.Fatalf("overview does not explain candidate counts: %v", got.Data["note"])
	}
}

func TestQualityEndpointReportsSourceFieldCoverageWithoutCallingItAttributionAbsence(t *testing.T) {
	api := API{
		snapshot: "fixture",
		works:    []Work{{SourceID: "/works/OL1W", Title: "A Work"}, {SourceID: ""}},
		editions: []Edition{
			{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Title: "Edition", PublicationDate: "2017", Languages: []string{"en", "fr"}, TranslationOf: "A Work", TranslatorCreditCandidates: []CreditCandidate{{Name: "Translator, Ada"}}},
			{SourceID: "/books/OL2M", Title: "Untitled metadata example", PublicationDate: "", Languages: []string{""}, TranslatedFrom: []any{}},
		},
	}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/quality", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Snapshot    string         `json:"snapshot"`
		Works       map[string]int `json:"works"`
		Editions    map[string]int `json:"editions"`
		Methodology string         `json:"methodology"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	for key, want := range map[string]int{"records": 2, "records_with_title": 2, "records_with_work_link": 1, "records_with_publication_date": 1, "records_with_language_code": 1, "records_with_translator_credit_candidate": 1, "translator_credit_candidate_mentions": 1, "records_with_translation_of_field": 1, "records_with_translated_from_field": 0, "records_without_publication_date": 1, "records_without_language_code": 1} {
		if got.Editions[key] != want {
			t.Errorf("editions.%s = %d, want %d", key, got.Editions[key], want)
		}
	}
	if got.Works["records_without_title"] != 1 || got.Works["records_without_source_id"] != 1 {
		t.Errorf("unexpected work field counts: %+v", got.Works)
	}
	if !strings.Contains(got.Methodology, "not proof") || got.Snapshot != "fixture" {
		t.Errorf("missing snapshot or interpretation caveat: %+v", got)
	}
}

func TestEditionsAreExposedSeparatelyFromWorkRecords(t *testing.T) {
	api := API{snapshot: "fixture", editions: []Edition{{SourceID: "/books/OL1M", WorkSourceID: "/works/OL2W", Title: "Example translated edition", Languages: []string{"fr"}}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/editions?q=translated", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d", w.Code)
	}
	var got struct {
		Data  []Edition `json:"data"`
		Total int       `json:"total"`
	}
	if e := json.Unmarshal(w.Body.Bytes(), &got); e != nil {
		t.Fatal(e)
	}
	if got.Total != 1 || got.Data[0].Languages[0] != "fr" {
		t.Fatalf("unexpected editions: %+v", got)
	}
}

func TestEditionExportIsBoundedAndIncludesSnapshotMetadata(t *testing.T) {
	api := API{snapshot: "starter-2026-12", editions: []Edition{
		{SourceID: "/books/OL1M", Title: "=HYPERLINK(\"https://example.invalid\")", Languages: []string{"fr"}},
		{SourceID: "/books/OL2M", Title: "A second edition"},
	}}
	h := NewHandler(api)
	jsonResponse := httptest.NewRecorder()
	h.ServeHTTP(jsonResponse, httptest.NewRequest("GET", "/api/v1/exports/editions?format=json&limit=1", nil))
	if jsonResponse.Code != 200 {
		t.Fatalf("JSON status=%d body=%s", jsonResponse.Code, jsonResponse.Body.String())
	}
	var got struct {
		Total       int       `json:"total"`
		Exported    int       `json:"exported"`
		Truncated   bool      `json:"truncated"`
		Snapshot    string    `json:"snapshot"`
		Methodology string    `json:"methodology_version"`
		Data        []Edition `json:"data"`
	}
	if err := json.Unmarshal(jsonResponse.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.Total != 2 || got.Exported != 1 || !got.Truncated || got.Snapshot != api.snapshot || got.Methodology != "edition-metadata-v1" || len(got.Data) != 1 {
		t.Fatalf("unexpected JSON export: %+v", got)
	}

	csvResponse := httptest.NewRecorder()
	h.ServeHTTP(csvResponse, httptest.NewRequest("GET", "/api/v1/exports/editions?format=csv", nil))
	if csvResponse.Code != 200 || csvResponse.Header().Get("Content-Type") != "text/csv; charset=utf-8" {
		t.Fatalf("CSV status=%d content-type=%q", csvResponse.Code, csvResponse.Header().Get("Content-Type"))
	}
	if csvResponse.Header().Get("X-Snapshot") != api.snapshot || csvResponse.Header().Get("X-Export-Truncated") != "false" {
		t.Fatalf("missing export metadata: %+v", csvResponse.Header())
	}
	if !strings.Contains(csvResponse.Body.String(), "'=HYPERLINK") {
		t.Fatalf("CSV formula was not neutralized: %s", csvResponse.Body.String())
	}
}

func TestEditionExportRejectsUnsafeBoundsAndUnknownFormats(t *testing.T) {
	h := NewHandler(API{})
	for _, path := range []string{
		"/api/v1/exports/editions?limit=5001",
		"/api/v1/exports/editions?limit=0",
		"/api/v1/exports/editions?format=xml",
		"/api/v1/exports/editions?q=" + strings.Repeat("x", 201),
	} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if w.Code != 400 {
			t.Errorf("%s status=%d want=400", path, w.Code)
		}
	}
}

func TestCorsAllowsLoopbackOnly(t *testing.T) {
	for _, tc := range []struct{ origin, want string }{{"http://localhost:3005", "http://localhost:3005"}, {"https://attacker.example", ""}} {
		req := httptest.NewRequest("GET", "/health", nil)
		req.Header.Set("Origin", tc.origin)
		w := httptest.NewRecorder()
		NewHandler(API{}).ServeHTTP(w, req)
		if got := w.Header().Get("Access-Control-Allow-Origin"); got != tc.want {
			t.Errorf("origin %q: got %q want %q", tc.origin, got, tc.want)
		}
	}
}

func TestLanguageSummaryCountsEditionRecordsNotTranslations(t *testing.T) {
	api := API{snapshot: "fixture", editions: []Edition{{Languages: []string{"fr", "en"}}, {Languages: []string{"fr"}}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/languages", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d", w.Code)
	}
	var got struct {
		Data []struct {
			Language string `json:"language"`
			Count    int    `json:"edition_records"`
		} `json:"data"`
		Measure string `json:"measure"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if len(got.Data) != 2 || got.Data[0].Language != "fr" || got.Data[0].Count != 2 || !strings.Contains(got.Measure, "not translation counts") {
		t.Fatalf("unexpected summary: %+v", got)
	}
}

func TestTranslatorEndpointReturnsOnlySourceCreditCandidates(t *testing.T) {
	api := API{snapshot: "fixture", editions: []Edition{{SourceID: "/books/OL1M", Title: "Edition", WorkSourceID: "/works/OL2W", TranslatorCreditCandidates: []CreditCandidate{{Name: "Translator, Ada", Method: "structured_role", Confidence: "source_attributed_candidate"}}}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/translators?q=Ada", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d", w.Code)
	}
	var got struct {
		Data []struct {
			Name    string `json:"name_as_recorded"`
			Credits int    `json:"candidate_credits"`
			Status  string `json:"identity_status"`
		} `json:"data"`
		Note string `json:"note"`
	}
	if e := json.Unmarshal(w.Body.Bytes(), &got); e != nil {
		t.Fatal(e)
	}
	if len(got.Data) != 1 || got.Data[0].Credits != 1 || got.Data[0].Status != "unresolved_source_attributed_candidate" || !strings.Contains(got.Note, "not deduplicated") {
		t.Fatalf("unexpected: %+v", got)
	}
}

func TestWorkDetailEditionsAndEvidenceStayScopedToWork(t *testing.T) {
	api := API{snapshot: "fixture", works: []Work{{SourceID: "/works/OL1W", Title: "A Work"}, {SourceID: "/works/OL2W", Title: "Other"}}, editions: []Edition{{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Title: "A translated edition", TranslationOf: "Source title", TranslatorCreditCandidates: []CreditCandidate{{Name: "Credit, Ada"}}}, {SourceID: "/books/OL2M", WorkSourceID: "/works/OL2W", Title: "Unrelated"}}}
	h := NewHandler(api)
	for _, tc := range []struct {
		path string
		want int
	}{{"/api/v1/works/OL1W", 200}, {"/api/v1/works/OL1W/editions", 200}, {"/api/v1/works/OL1W/evidence", 200}, {"/api/v1/works/OL9W", 404}} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", tc.path, nil))
		if w.Code != tc.want {
			t.Errorf("%s status=%d want=%d", tc.path, w.Code, tc.want)
		}
		if strings.HasSuffix(tc.path, "/editions") {
			var got struct {
				Total int       `json:"total"`
				Data  []Edition `json:"data"`
			}
			_ = json.Unmarshal(w.Body.Bytes(), &got)
			if got.Total != 1 || got.Data[0].SourceID != "/books/OL1M" {
				t.Errorf("wrong editions: %+v", got)
			}
		}
	}
}

func TestGraphKeepsCatalogAssociationDistinctFromUnresolvedVersionCandidate(t *testing.T) {
	api := API{snapshot: "fixture", works: []Work{{SourceID: "/works/OL1W", Title: "The Stranger"}, {SourceID: "/works/OL2W", Title: "Other work"}}, editions: []Edition{{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Title: "The Stranger", TranslationOf: "THE STRANGER"}, {SourceID: "/books/OL2M", WorkSourceID: "/works/OL2W", Title: "Translated title", TranslationOf: "THE STRANGER"}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/graph?limit=10", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Nodes      []GraphNode `json:"nodes"`
		Edges      []GraphEdge `json:"edges"`
		TotalNodes int         `json:"totalNodes"`
		Truncated  bool        `json:"truncated"`
	}
	if e := json.Unmarshal(w.Body.Bytes(), &got); e != nil {
		t.Fatal(e)
	}
	if got.TotalNodes != 4 || len(got.Nodes) != 4 || len(got.Edges) != 3 || got.Truncated {
		t.Fatalf("unexpected graph payload: %+v", got)
	}
	candidates := 0
	for _, edge := range got.Edges {
		if edge.Relationship == "RELATED_VERSION_OF" && edge.Status != "needs_review" {
			t.Fatalf("candidate was promoted: %+v", edge)
		}
		if edge.Relationship == "RELATED_VERSION_OF" {
			candidates++
			if edge.Source != "/books/OL2M" {
				t.Fatalf("self-match candidate should be omitted: %+v", edge)
			}
		}
	}
	if candidates != 1 {
		t.Fatalf("expected one non-self candidate edge, got %d", candidates)
	}
}
func TestGraphCapsRequestedNodes(t *testing.T) {
	w := httptest.NewRecorder()
	NewHandler(API{}).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/graph?limit=501", nil))
	if w.Code != 400 {
		t.Fatalf("status=%d", w.Code)
	}
}

func TestGraphCanReturnBoundedWorkNeighborhood(t *testing.T) {
	api := API{
		works: []Work{{SourceID: "/works/OL1W", Title: "Original"}, {SourceID: "/works/OL2W", Title: "Another work"}},
		editions: []Edition{
			{SourceID: "/books/OL1M", WorkSourceID: "/works/OL1W", Title: "Edition", TranslationOf: "Another work"},
			{SourceID: "/books/OL2M", WorkSourceID: "/works/OL2W", Title: "Another edition"},
		},
	}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/graph?limit=10&work_id=%2Fworks%2FOL1W", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Nodes  []GraphNode `json:"nodes"`
		Edges  []GraphEdge `json:"edges"`
		WorkID string      `json:"workID"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.WorkID != "/works/OL1W" || len(got.Nodes) != 3 || len(got.Edges) != 2 {
		t.Fatalf("unexpected neighborhood payload: %+v", got)
	}
}

func TestGraphUnknownWorkNeighborhoodReturnsNotFound(t *testing.T) {
	w := httptest.NewRecorder()
	NewHandler(API{}).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/graph?work_id=%2Fworks%2FOL404W", nil))
	if w.Code != 404 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
}
