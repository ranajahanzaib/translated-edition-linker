package main

import (
	"encoding/json"
	"net/http/httptest"
	"strconv"
	"testing"
)

func TestLanguageFlowsUsesSameEditionSourceAssertionsAndNormalizesCodes(t *testing.T) {
	api := API{snapshot: "fixture", editions: []Edition{
		{SourceID: "/books/OL1M", Title: "French edition", TranslatedFrom: []any{map[string]any{"key": "/languages/rus"}}, Languages: []string{"fr"}},
		{SourceID: "/books/OL2M", Title: "English edition", TranslatedFrom: []any{map[string]any{"key": "/languages/rus"}}, Languages: []string{"en"}},
		{SourceID: "/books/OL3M", Title: "Catalog language only", Languages: []string{"fr"}},
		{SourceID: "/books/OL4M", Title: "No target language", TranslatedFrom: []any{map[string]any{"key": "/languages/eng"}}},
	}}
	result := languageFlows(api)
	if result.Snapshot != "fixture" || len(result.Data) != 2 {
		t.Fatalf("unexpected pairs: %+v", result)
	}
	if result.Data[0].SourceLanguage != "ru" || result.Data[0].CandidateEditions != 1 {
		t.Fatalf("source alias was not normalized: %+v", result.Data[0])
	}
	if result.Data[1].SourceLanguage != "ru" || result.Data[1].CandidateEditions != 1 {
		t.Fatalf("target pair missing: %+v", result.Data[1])
	}
	if result.Data[0].Evidence[0].EditionID == "" || result.Data[0].Evidence[0].Source[0] != "ru" {
		t.Fatalf("source evidence missing: %+v", result.Data[0].Evidence[0])
	}
	if result.MethodologyVersion != "source-language-pairs-v1" {
		t.Fatalf("methodology version=%q", result.MethodologyVersion)
	}
}

func TestLanguageFlowEndpointExplainsCandidateInterpretation(t *testing.T) {
	api := API{editions: []Edition{{SourceID: "/books/OL1M", TranslatedFrom: "/languages/eng", Languages: []string{"urd"}}}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/languages/flows", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got languageFlowResponse
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if len(got.Data) != 1 || got.Data[0].SourceLanguage != "en" || got.Data[0].TargetLanguage != "ur" {
		t.Fatalf("unexpected canonicalized pair: %+v", got.Data)
	}
	if got.Data[0].CandidateEditions != 1 || got.Interpretation == "" {
		t.Fatalf("candidate semantics missing: %+v", got)
	}
}

func TestCanonicalLanguageIgnoresNonLanguageTitles(t *testing.T) {
	if _, ok := canonicalLanguage("The Stranger"); ok {
		t.Fatal("ordinary title was accepted as a language")
	}
	if value, ok := canonicalLanguage("/languages/fre"); !ok || value != "fr" {
		t.Fatalf("fre alias = %q, %v", value, ok)
	}
}

func TestLanguageFlowEvidenceListIsCappedWithoutChangingCounts(t *testing.T) {
	api := API{editions: make([]Edition, 0, 30)}
	for i := 0; i < 30; i++ {
		api.editions = append(api.editions, Edition{SourceID: "/books/OL" + strconv.Itoa(i) + "M", TranslatedFrom: "/languages/rus", Languages: []string{"en"}})
	}
	got := languageFlows(api).Data[0]
	if got.CandidateEditions != 30 || len(got.Evidence) != maxLanguageFlowEvidence || !got.EvidenceTruncated {
		t.Fatalf("unexpected evidence cap: count=%d evidence=%d truncated=%v", got.CandidateEditions, len(got.Evidence), got.EvidenceTruncated)
	}
}

func TestLanguageFlowExportIsBoundedAndCarriesSnapshot(t *testing.T) {
	api := API{snapshot: "edition-snapshot", editions: []Edition{
		{SourceID: "/books/OL1M", TranslatedFrom: "/languages/rus", Languages: []string{"en"}},
		{SourceID: "/books/OL2M", TranslatedFrom: "/languages/rus", Languages: []string{"fr"}},
	}}
	w := httptest.NewRecorder()
	NewHandler(api).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/exports/language-flows?format=json&limit=1&q=ru", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var got struct {
		Data           []languageFlow `json:"data"`
		Snapshot       string         `json:"snapshot"`
		Total          int            `json:"total"`
		Truncated      bool           `json:"truncated"`
		Interpretation string         `json:"interpretation"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if got.Snapshot != "edition-snapshot" || got.Total != 2 || !got.Truncated || len(got.Data) != 1 || got.Interpretation == "" {
		t.Fatalf("unexpected export: %+v", got)
	}
}
