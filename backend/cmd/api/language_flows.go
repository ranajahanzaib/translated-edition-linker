package main

import (
	"regexp"
	"sort"
	"strings"
)

type languageFlowEvidence struct {
	EditionID string   `json:"edition_id"`
	Title     string   `json:"edition_title"`
	Source    []string `json:"source_language_values"`
	Target    []string `json:"target_language_values"`
}

type languageFlow struct {
	SourceLanguage    string                 `json:"source_language"`
	TargetLanguage    string                 `json:"target_language"`
	CandidateEditions int                    `json:"candidate_edition_records"`
	Evidence          []languageFlowEvidence `json:"evidence"`
	EvidenceTruncated bool                   `json:"evidence_truncated"`
}

const maxLanguageFlowEvidence = 25

type languageFlowResponse struct {
	Data               []languageFlow `json:"data"`
	Snapshot           string         `json:"snapshot"`
	MethodologyVersion string         `json:"methodology_version"`
	Measure            string         `json:"measure"`
	Interpretation     string         `json:"interpretation"`
}

var openLibraryLanguageRef = regexp.MustCompile(`(?i)(?:^|/)languages/([a-z0-9-]+)$`)

func languageFlows(api API) languageFlowResponse {
	byPair := map[string]*languageFlow{}
	for _, edition := range api.editions {
		sourceValues := extractSourceLanguageValues(edition.TranslatedFrom)
		if len(sourceValues) == 0 || len(edition.Languages) == 0 {
			continue
		}
		targetValues := canonicalLanguageValues(edition.Languages)
		if len(targetValues) == 0 {
			continue
		}
		for _, source := range sourceValues {
			for _, target := range targetValues {
				key := source + "\x00" + target
				flow := byPair[key]
				if flow == nil {
					flow = &languageFlow{SourceLanguage: source, TargetLanguage: target, Evidence: []languageFlowEvidence{}}
					byPair[key] = flow
				}
				flow.CandidateEditions++
				if len(flow.Evidence) < maxLanguageFlowEvidence {
					flow.Evidence = append(flow.Evidence, languageFlowEvidence{EditionID: edition.SourceID, Title: edition.Title, Source: sourceValues, Target: targetValues})
				} else {
					flow.EvidenceTruncated = true
				}
			}
		}
	}
	rows := make([]languageFlow, 0, len(byPair))
	for _, flow := range byPair {
		rows = append(rows, *flow)
	}
	sort.Slice(rows, func(i, j int) bool {
		if rows[i].CandidateEditions != rows[j].CandidateEditions {
			return rows[i].CandidateEditions > rows[j].CandidateEditions
		}
		if rows[i].SourceLanguage != rows[j].SourceLanguage {
			return rows[i].SourceLanguage < rows[j].SourceLanguage
		}
		return rows[i].TargetLanguage < rows[j].TargetLanguage
	})
	return languageFlowResponse{
		Data: rows, Snapshot: api.snapshot, MethodologyVersion: "source-language-pairs-v1",
		Measure:        "edition records carrying both a source-language assertion and one or more target-language codes; multilingual records may count in multiple pairs; evidence lists are capped at 25 edition records per pair",
		Interpretation: "These are source-declared language-pair candidates, not independently confirmed translations or translation counts. The source language comes from translated_from and the target from languages on the same edition record. No intermediate-language path is inferred.",
	}
}

func extractSourceLanguageValues(value any) []string {
	set := map[string]bool{}
	var visit func(any)
	visit = func(item any) {
		switch typed := item.(type) {
		case string:
			if code, ok := canonicalLanguage(typed); ok {
				set[code] = true
			}
		case []any:
			for _, nested := range typed {
				visit(nested)
			}
		case map[string]any:
			for key, nested := range typed {
				if strings.EqualFold(key, "key") || strings.EqualFold(key, "language") || strings.EqualFold(key, "code") {
					visit(nested)
				}
			}
		}
	}
	visit(value)
	return sortedLanguageSet(set)
}

func canonicalLanguageValues(values []string) []string {
	set := map[string]bool{}
	for _, value := range values {
		if code, ok := canonicalLanguage(value); ok {
			set[code] = true
		}
	}
	return sortedLanguageSet(set)
}

func canonicalLanguage(value string) (string, bool) {
	value = strings.TrimSpace(value)
	if match := openLibraryLanguageRef.FindStringSubmatch(value); len(match) == 2 {
		value = strings.ToLower(match[1])
	} else {
		value = strings.ToLower(value)
	}
	aliases := map[string]string{
		"eng": "en", "en": "en", "fre": "fr", "fra": "fr", "fr": "fr", "ger": "de", "deu": "de", "de": "de",
		"rus": "ru", "ru": "ru", "spa": "es", "es": "es", "dut": "nl", "nld": "nl", "nl": "nl", "tur": "tr", "tr": "tr",
		"pol": "pl", "pl": "pl", "ita": "it", "it": "it", "ara": "ar", "ar": "ar", "per": "fa", "fas": "fa", "fa": "fa",
		"chi": "zh", "zho": "zh", "zh": "zh", "jpn": "ja", "ja": "ja", "urd": "ur", "ur": "ur",
	}
	if canonical, ok := aliases[value]; ok {
		return canonical, true
	}
	if len(value) == 2 || len(value) == 3 {
		for _, r := range value {
			if r < 'a' || r > 'z' {
				return "", false
			}
		}
		return value, true
	}
	return "", false
}

func sortedLanguageSet(set map[string]bool) []string {
	out := make([]string, 0, len(set))
	for value := range set {
		out = append(out, value)
	}
	sort.Strings(out)
	return out
}
