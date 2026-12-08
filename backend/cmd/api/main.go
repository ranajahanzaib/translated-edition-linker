package main

import (
	"bufio"
	"encoding/csv"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
	"unicode"

	"github.com/go-chi/chi/v5"
)

type Work struct {
	Source           string `json:"source"`
	SourceID         string `json:"source_id"`
	Title            string `json:"title"`
	NormalizedTitle  string `json:"normalized_title"`
	FirstPublishDate any    `json:"first_publish_date"`
	Authors          []any  `json:"authors"`
}
type CreditCandidate struct {
	Name       string         `json:"name_as_recorded"`
	Role       any            `json:"role_as_recorded"`
	Method     string         `json:"extraction_method"`
	Confidence string         `json:"confidence_category"`
	Evidence   map[string]any `json:"evidence"`
}
type Edition struct {
	SourceID                   string            `json:"source_id"`
	WorkSourceID               string            `json:"work_source_id"`
	Title                      string            `json:"title"`
	PublicationDate            any               `json:"publication_date"`
	Languages                  []string          `json:"languages"`
	Contributions              []any             `json:"contributions"`
	TranslationOf              any               `json:"translation_of"`
	TranslatedFrom             any               `json:"translated_from"`
	TranslationAssessment      map[string]any    `json:"translation_assessment"`
	TranslatorCreditCandidates []CreditCandidate `json:"translator_credit_candidates"`
}
type GraphNode struct {
	ID       string   `json:"id"`
	Label    string   `json:"label"`
	Kind     string   `json:"kind"`
	Language []string `json:"language,omitempty"`
}
type GraphEdge struct {
	ID           string           `json:"id"`
	Source       string           `json:"source"`
	Target       string           `json:"target"`
	Relationship string           `json:"relationship"`
	Status       string           `json:"status"`
	Evidence     []map[string]any `json:"evidence"`
}
type API struct {
	works           []Work
	editions        []Edition
	snapshot        string
	reviewDecisions []ReviewDecision
	reviewPath      string
	reviewToken     string
	manifestPath    string
}

const defaultAPIAddr = "127.0.0.1:8080"

func load(path string) ([]Work, error) {
	f, e := os.Open(path)
	if e != nil {
		return nil, e
	}
	defer f.Close()
	var out []Work
	s := bufio.NewScanner(f)
	s.Buffer(make([]byte, 64*1024), 4*1024*1024)
	for s.Scan() {
		var w Work
		if e = json.Unmarshal(s.Bytes(), &w); e != nil {
			return nil, e
		}
		out = append(out, w)
	}
	return out, s.Err()
}
func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	path := os.Getenv("WORKS_JSONL")
	api := API{}
	if path != "" {
		ws, e := load(path)
		if e != nil {
			logger.Error("load works", "error", e)
			os.Exit(1)
		}
		api.works = ws
		api.snapshot = path
	}
	if editionPath := os.Getenv("EDITIONS_JSONL"); editionPath != "" {
		es, e := loadEditions(editionPath)
		if e != nil {
			logger.Error("load editions", "error", e)
			os.Exit(1)
		}
		api.editions = es
	}
	api.reviewPath = os.Getenv("REVIEW_DECISIONS_JSONL")
	api.reviewToken = os.Getenv("REVIEW_API_TOKEN")
	api.manifestPath = env("DATASET_MANIFEST_JSON", "data/processed/starter/manifest.json")
	decisions, e := loadReviewDecisions(api.reviewPath)
	if e != nil {
		logger.Error("load review history", "error", e)
		os.Exit(1)
	}
	api.reviewDecisions = decisions
	r := NewHandler(api)
	srv := &http.Server{Addr: env("API_ADDR", defaultAPIAddr), Handler: r, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 60 * time.Second}
	logger.Info("API listening", "addr", srv.Addr)
	if e := srv.ListenAndServe(); e != nil && e != http.ErrServerClosed {
		logger.Error("API stopped", "error", e)
		os.Exit(1)
	}
}
func NewHandler(api API) http.Handler {
	r := chi.NewRouter()
	var requestCount atomic.Int64
	limiter := newRateLimiter(120, time.Minute)
	r.Use(func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
			requestCount.Add(1)
			if !limiter.allow(clientIP(req)) {
				w.Header().Set("Retry-After", "60")
				write(w, http.StatusTooManyRequests, map[string]any{"error": "rate limit exceeded"})
				return
			}
			w.Header().Set("X-Content-Type-Options", "nosniff")
			origin := req.Header.Get("Origin")
			if isLoopbackOrigin(origin) {
				w.Header().Set("Access-Control-Allow-Origin", origin)
				w.Header().Set("Vary", "Origin")
				w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
				w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization")
			}
			if req.Method == http.MethodOptions {
				w.WriteHeader(http.StatusNoContent)
				return
			}
			next.ServeHTTP(w, req)
		})
	})
	r.Get("/health", func(w http.ResponseWriter, _ *http.Request) { write(w, 200, map[string]any{"status": "ok"}) })
	r.Get("/ready", func(w http.ResponseWriter, _ *http.Request) {
		if api.snapshot == "" {
			write(w, 503, map[string]any{"status": "not_ready", "reason": "WORKS_JSONL is not configured"})
			return
		}
		write(w, 200, map[string]any{"status": "ready", "records": len(api.works), "snapshot": api.snapshot})
	})
	registerDatasetRoutes(r, api)
	root := r
	r.Route("/api/v1", func(r chi.Router) {
		api.registerReviewRoutes(r)
		registerAnalyticsExportRoutes(r, api)
		registerLanguageFlowExportRoute(r, api)
		registerExtendedRoutes(r, root, api, &requestCount)
		r.Get("/languages/flows", func(w http.ResponseWriter, _ *http.Request) { write(w, 200, languageFlows(api)) })
		r.Get("/languages/matrix", func(w http.ResponseWriter, _ *http.Request) { write(w, 200, languageFlows(api)) })
		r.Get("/graph", func(w http.ResponseWriter, q *http.Request) {
			limit := 200
			if raw := q.URL.Query().Get("limit"); raw != "" {
				n, err := strconv.Atoi(raw)
				if err != nil || n < 10 || n > 500 {
					write(w, 400, map[string]any{"error": "limit must be between 10 and 500"})
					return
				}
				limit = n
			}
			allNodes := make([]GraphNode, 0, len(api.works)+len(api.editions))
			workByTitle := map[string][]string{}
			workByID := make(map[string]Work, len(api.works))
			for _, work := range api.works {
				allNodes = append(allNodes, GraphNode{ID: work.SourceID, Label: work.Title, Kind: "work"})
				workByID[work.SourceID] = work
				if work.Title != "" {
					key := normalizeGraphTitle(work.Title)
					workByTitle[key] = append(workByTitle[key], work.SourceID)
				}
			}
			reviewDecisions := api.reviewDecisions
			if api.reviewPath != "" {
				var err error
				reviewDecisions, err = loadReviewDecisions(api.reviewPath)
				if err != nil {
					write(w, http.StatusInternalServerError, map[string]any{"error": "unable to load review history"})
					return
				}
			}
			latestReview := make(map[string]ReviewDecision)
			for _, decision := range reviewDecisions {
				latestReview[decision.CandidateID] = decision
			}
			current := api
			current.reviewDecisions = reviewDecisions
			current.reviewPath = ""
			expressionGroups := current.expressionGroups()
			for _, expression := range expressionGroups {
				label := "Expression"
				if len(expression.Languages) > 0 {
					label += " · " + strings.Join(expression.Languages, ", ")
				}
				allNodes = append(allNodes, GraphNode{ID: "expression:" + expression.ID, Label: label, Kind: "expression", Language: expression.Languages})
			}
			allEdges := []GraphEdge{}
			for _, edition := range api.editions {
				allNodes = append(allNodes, GraphNode{ID: edition.SourceID, Label: edition.Title, Kind: "edition", Language: edition.Languages})
				if edition.WorkSourceID != "" {
					allEdges = append(allEdges, GraphEdge{ID: edition.SourceID + "-catalog-work-association-" + edition.WorkSourceID, Source: edition.SourceID, Target: edition.WorkSourceID, Relationship: "CATALOG_WORK_ASSOCIATION", Status: "source_linked", Evidence: []map[string]any{{"source_id": edition.SourceID, "claim": "Open Library associates this edition record with this work record; expression identity is unresolved"}}})
				}
				if title, ok := edition.TranslationOf.(string); ok {
					targets := workByTitle[normalizeGraphTitle(title)]
					if len(targets) == 1 && targets[0] != edition.WorkSourceID {
						target := targets[0]
						edge := GraphEdge{ID: edition.SourceID + "-version-candidate-" + target, Source: edition.SourceID, Target: target, Relationship: "RELATED_VERSION_OF", Status: "needs_review", Evidence: []map[string]any{{"source_id": edition.SourceID, "field": "translation_of", "value": title}}}
						if decision, ok := latestReview[reviewCandidateID(edition.SourceID, target)]; ok {
							edge.Evidence = append(edge.Evidence, map[string]any{"type": "human_review_decision", "action": decision.Action, "relationship": decision.Relationship, "reason": decision.Reason, "reviewer": decision.Reviewer, "created_at": decision.CreatedAt})
							switch decision.Action {
							case "accept":
								edge.Status = "reviewed_source_assertion"
							case "reject":
								edge.Status = "rejected_candidate"
							case "reclassify":
								edge.Status = "reviewed_reclassification"
								edge.Relationship = strings.ToUpper(strings.ReplaceAll(decision.Relationship, "_", " "))
							case "keep_separate":
								edge.Status = "reviewed_separate"
							case "mark_unresolved":
								edge.Status = "unresolved"
							}
						}
						allEdges = append(allEdges, edge)
					}
				}
			}
			for _, expression := range expressionGroups {
				expressionID := "expression:" + expression.ID
				expressionEvidence := make([]map[string]any, 0, len(expression.EditionIDs))
				for _, editionID := range expression.EditionIDs {
					decision := latestReview[reviewCandidateID(editionID, expression.WorkID)]
					item := map[string]any{"source_id": editionID, "type": "human_review_decision", "action": decision.Action, "reason": decision.Reason, "reviewer": decision.Reviewer, "created_at": decision.CreatedAt}
					expressionEvidence = append(expressionEvidence, item)
					allEdges = append(allEdges, GraphEdge{ID: editionID + "-edition-of-expression-" + expression.ID, Source: editionID, Target: expressionID, Relationship: "EDITION_OF", Status: "reviewed_assignment", Evidence: []map[string]any{item}})
				}
				if len(expressionEvidence) > 0 {
					allEdges = append(allEdges, GraphEdge{ID: expressionID + "-expression-of-" + expression.WorkID, Source: expressionID, Target: expression.WorkID, Relationship: "EXPRESSION_OF", Status: "reviewed_assignment", Evidence: expressionEvidence})
				}
			}
			requestedWork := q.URL.Query().Get("work_id")
			if len(requestedWork) > 200 {
				write(w, 400, map[string]any{"error": "work_id is too long"})
				return
			}
			selectedNodes := allNodes
			if requestedWork != "" {
				found := false
				selected := map[string]GraphNode{}
				for _, work := range api.works {
					if work.SourceID == requestedWork {
						found = true
						selected[work.SourceID] = GraphNode{ID: work.SourceID, Label: work.Title, Kind: "work"}
						break
					}
				}
				if !found {
					write(w, 404, map[string]any{"error": "work_id not found"})
					return
				}
				for _, edition := range api.editions {
					if edition.WorkSourceID == requestedWork {
						selected[edition.SourceID] = GraphNode{ID: edition.SourceID, Label: edition.Title, Kind: "edition", Language: edition.Languages}
					}
				}
				for _, expression := range expressionGroups {
					if expression.WorkID != requestedWork {
						continue
					}
					selected["expression:"+expression.ID] = GraphNode{ID: "expression:" + expression.ID, Label: "Expression · " + strings.Join(expression.Languages, ", "), Kind: "expression", Language: expression.Languages}
					for _, editionID := range expression.EditionIDs {
						for _, edition := range api.editions {
							if edition.SourceID == editionID {
								selected[edition.SourceID] = GraphNode{ID: edition.SourceID, Label: edition.Title, Kind: "edition", Language: edition.Languages}
								break
							}
						}
					}
				}
				for _, edge := range allEdges {
					if _, ok := selected[edge.Source]; ok {
						for _, node := range allNodes {
							if node.ID == edge.Target {
								selected[node.ID] = node
								break
							}
						}
					}
				}
				selectedNodes = make([]GraphNode, 0, len(selected))
				selectedNodes = append(selectedNodes, selected[requestedWork])
				for id, node := range selected {
					if id != requestedWork {
						selectedNodes = append(selectedNodes, node)
					}
				}
				sort.Slice(selectedNodes[1:], func(i, j int) bool { return selectedNodes[i+1].ID < selectedNodes[j+1].ID })
			} else {
				sort.Slice(selectedNodes, func(i, j int) bool { return selectedNodes[i].ID < selectedNodes[j].ID })
			}
			// Keep both nodes and edges bounded, with stable ordering for reproducible exploration.
			totalNodes := len(selectedNodes)
			truncated := totalNodes > limit
			if truncated {
				selectedNodes = selectedNodes[:limit]
			}
			included := map[string]bool{}
			for _, n := range selectedNodes {
				included[n.ID] = true
			}
			edges := []GraphEdge{}
			for _, e := range allEdges {
				if included[e.Source] && included[e.Target] {
					edges = append(edges, e)
				}
			}
			totalEdges := len(edges)
			truncatedEdges := totalEdges > 1000
			if truncatedEdges {
				edges = edges[:1000]
			}
			write(w, 200, map[string]any{"nodes": selectedNodes, "edges": edges, "totalNodes": totalNodes, "totalEdges": totalEdges, "truncated": truncated, "truncatedEdges": truncatedEdges, "workID": requestedWork, "snapshot": api.snapshot, "note": "Catalog work associations preserve source grouping and do not establish expression identity. Reviewers may assign editions to a shared expression only when work and language sets match. The original expression remains unresolved unless independently identified."})
		})
		r.Get("/overview", func(w http.ResponseWriter, _ *http.Request) {
			editionOfAssociations := 0
			translationFieldCandidates := 0
			confirmedTranslationLinks := 0
			translatorCreditCandidates := 0
			languages := map[string]struct{}{}
			for _, edition := range api.editions {
				if edition.WorkSourceID != "" {
					editionOfAssociations++
				}
				if hasSourceValue(edition.TranslationOf) {
					translationFieldCandidates++
				}
				translatorCreditCandidates += len(edition.TranslatorCreditCandidates)
				for _, language := range edition.Languages {
					if language != "" {
						languages[language] = struct{}{}
					}
				}
			}
			current := api
			if api.reviewPath != "" {
				decisions, err := loadReviewDecisions(api.reviewPath)
				if err != nil {
					write(w, http.StatusInternalServerError, map[string]any{"error": "unable to load review history"})
					return
				}
				current.reviewDecisions = decisions
				current.reviewPath = ""
			}
			for _, candidate := range current.reviewCandidates() {
				if candidate.LatestDecision != nil && candidate.LatestDecision.Action == "accept" {
					confirmedTranslationLinks++
				}
			}
			write(w, 200, map[string]any{"data": map[string]any{
				"status":                       map[bool]string{true: "ready", false: "awaiting_ingestion"}[api.snapshot != ""],
				"works":                        len(api.works),
				"editions":                     len(api.editions),
				"edition_of_associations":      editionOfAssociations,
				"translation_field_candidates": translationFieldCandidates,
				"translator_credit_candidates": translatorCreditCandidates,
				"represented_language_codes":   len(languages),
				"confirmed_translation_links":  confirmedTranslationLinks,
				"note":                         "Counts describe source records, unreviewed fields, and explicit human decisions in this snapshot. Translation fields and translator mentions remain candidates; a link is counted as confirmed only after an authenticated reviewer accepts it.",
			}, "snapshot": api.snapshot})
		})
		r.Get("/quality", func(w http.ResponseWriter, _ *http.Request) {
			type languageCoverage struct {
				Language string `json:"language"`
				Records  int    `json:"edition_records"`
			}
			languageCounts := map[string]int{}
			withTitle, withWorkLink, withDate, withLanguage := 0, 0, 0, 0
			withCreditCandidateRecord, creditCandidateMentions := 0, 0
			withTranslationOf, withTranslatedFrom := 0, 0
			for _, edition := range api.editions {
				if strings.TrimSpace(edition.Title) != "" {
					withTitle++
				}
				if strings.TrimSpace(edition.WorkSourceID) != "" {
					withWorkLink++
				}
				if hasSourceValue(edition.PublicationDate) {
					withDate++
				}
				if hasSourceValue(edition.TranslationOf) {
					withTranslationOf++
				}
				if hasSourceValue(edition.TranslatedFrom) {
					withTranslatedFrom++
				}
				if len(edition.TranslatorCreditCandidates) > 0 {
					withCreditCandidateRecord++
				}
				creditCandidateMentions += len(edition.TranslatorCreditCandidates)
				foundLanguage := false
				for _, language := range edition.Languages {
					if code := strings.TrimSpace(language); code != "" {
						languageCounts[code]++
						foundLanguage = true
					}
				}
				if foundLanguage {
					withLanguage++
				}
			}
			languages := make([]languageCoverage, 0, len(languageCounts))
			for code, count := range languageCounts {
				languages = append(languages, languageCoverage{Language: code, Records: count})
			}
			sort.Slice(languages, func(i, j int) bool {
				if languages[i].Records == languages[j].Records {
					return languages[i].Language < languages[j].Language
				}
				return languages[i].Records > languages[j].Records
			})
			workRecordsWithoutTitle, workRecordsWithoutSourceID := 0, 0
			for _, work := range api.works {
				if strings.TrimSpace(work.Title) == "" {
					workRecordsWithoutTitle++
				}
				if strings.TrimSpace(work.SourceID) == "" {
					workRecordsWithoutSourceID++
				}
			}
			write(w, 200, map[string]any{
				"snapshot": api.snapshot,
				"works":    map[string]any{"records": len(api.works), "records_without_title": workRecordsWithoutTitle, "records_without_source_id": workRecordsWithoutSourceID},
				"editions": map[string]any{
					"records":                                  len(api.editions),
					"records_with_title":                       withTitle,
					"records_with_work_link":                   withWorkLink,
					"records_with_publication_date":            withDate,
					"records_with_language_code":               withLanguage,
					"records_with_translator_credit_candidate": withCreditCandidateRecord,
					"translator_credit_candidate_mentions":     creditCandidateMentions,
					"records_with_translation_of_field":        withTranslationOf,
					"records_with_translated_from_field":       withTranslatedFrom,
					"records_without_publication_date":         len(api.editions) - withDate,
					"records_without_language_code":            len(api.editions) - withLanguage,
				},
				"language_edition_records": languages,
				"methodology":              "Counts measure field presence in normalized source records. A record without an extracted translator-credit candidate is not proof that the publication has no translator. Translation fields are source assertions, not confirmed relationships.",
			})
		})
		r.Get("/works", func(w http.ResponseWriter, q *http.Request) {
			limit := 50
			if v := q.URL.Query().Get("limit"); v != "" {
				n, e := strconv.Atoi(v)
				if e != nil || n != 20 && n != 50 && n != 100 {
					write(w, 400, map[string]any{"error": "limit must be 20, 50, or 100"})
					return
				}
				limit = n
			}
			filtered := filter(api.works, q.URL.Query().Get("q"))
			offset := 0
			if c := q.URL.Query().Get("cursor"); c != "" {
				offset = min(decodeCursor(c), len(filtered))
			} else if v := q.URL.Query().Get("offset"); v != "" {
				n, e := strconv.Atoi(v)
				if e != nil || n < 0 || n > len(filtered) {
					write(w, 400, map[string]any{"error": "invalid offset"})
					return
				}
				offset = n
			}
			end := min(offset+limit, len(filtered))
			var nextCursor any
			if end < len(filtered) {
				nextCursor = encodeCursor(end)
			}
			write(w, 200, map[string]any{"data": filtered[offset:end], "total": len(filtered), "next_cursor": nextCursor, "nextOffset": func() any {
				if end < len(filtered) {
					return end
				}
				return nil
			}(), "snapshot": api.snapshot})
		})
		r.Get("/works/{workID}", func(w http.ResponseWriter, req *http.Request) {
			id := "/works/" + chi.URLParam(req, "workID")
			for _, work := range api.works {
				if work.SourceID == id {
					write(w, 200, map[string]any{"data": work, "snapshot": api.snapshot})
					return
				}
			}
			write(w, 404, map[string]any{"error": "work not found"})
		})
		r.Get("/works/{workID}/editions", func(w http.ResponseWriter, req *http.Request) {
			id := "/works/" + chi.URLParam(req, "workID")
			rows := []Edition{}
			for _, edition := range api.editions {
				if edition.WorkSourceID == id {
					rows = append(rows, edition)
				}
			}
			write(w, 200, map[string]any{"data": rows, "total": len(rows), "snapshot": api.snapshot})
		})
		r.Get("/works/{workID}/translations", func(w http.ResponseWriter, req *http.Request) {
			id := "/works/" + chi.URLParam(req, "workID")
			found := false
			for _, work := range api.works {
				if work.SourceID == id {
					found = true
					break
				}
			}
			if !found {
				write(w, 404, map[string]any{"error": "work not found"})
				return
			}
			rows := make([]ReviewCandidate, 0)
			for _, candidate := range api.reviewCandidates() {
				if candidate.TargetWorkID == id {
					rows = append(rows, candidate)
				}
			}
			write(w, 200, map[string]any{"data": rows, "total": len(rows), "snapshot": api.snapshot, "note": "Rows are unique exact-title source assertions. Open candidates are unconfirmed; accepted decisions have reviewer and rationale evidence. This is not a complete translation bibliography."})
		})
		r.Get("/works/{workID}/evidence", func(w http.ResponseWriter, req *http.Request) {
			id := "/works/" + chi.URLParam(req, "workID")
			evidence := []map[string]any{}
			for _, edition := range api.editions {
				if edition.WorkSourceID != id {
					continue
				}
				for _, credit := range edition.TranslatorCreditCandidates {
					evidence = append(evidence, map[string]any{"type": "translator_credit_candidate", "edition_id": edition.SourceID, "edition_title": edition.Title, "candidate": credit})
				}
				if edition.TranslationOf != nil {
					evidence = append(evidence, map[string]any{"type": "translation_of_source_field", "edition_id": edition.SourceID, "edition_title": edition.Title, "value": edition.TranslationOf, "status": "needs_review"})
				}
			}
			write(w, 200, map[string]any{"data": evidence, "total": len(evidence), "note": "Source assertions are exposed for review and are not confirmed relationships.", "snapshot": api.snapshot})
		})
		r.Get("/editions", func(w http.ResponseWriter, q *http.Request) {
			term := strings.ToLower(strings.TrimSpace(q.URL.Query().Get("q")))
			if len(term) > 200 {
				write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
				return
			}
			matches := make([]Edition, 0)
			for _, e := range api.editions {
				if term == "" || strings.Contains(strings.ToLower(e.Title), term) || strings.Contains(strings.ToLower(e.SourceID), term) {
					matches = append(matches, e)
				}
			}
			limit := 50
			if v := q.URL.Query().Get("limit"); v != "" {
				n, err := strconv.Atoi(v)
				if err != nil || (n != 20 && n != 50 && n != 100) {
					write(w, 400, map[string]any{"error": "limit must be 20, 50, or 100"})
					return
				}
				limit = n
			}
			offset := 0
			if v := q.URL.Query().Get("offset"); v != "" {
				n, err := strconv.Atoi(v)
				if err != nil || n < 0 || n > len(matches) {
					write(w, 400, map[string]any{"error": "invalid offset"})
					return
				}
				offset = n
			}
			end := min(offset+limit, len(matches))
			write(w, 200, map[string]any{"data": matches[offset:end], "total": len(matches), "nextOffset": func() any {
				if end < len(matches) {
					return end
				}
				return nil
			}(), "snapshot": api.snapshot})
		})
		r.Get("/exports/editions", func(w http.ResponseWriter, q *http.Request) {
			term := strings.TrimSpace(q.URL.Query().Get("q"))
			if len(term) > 200 {
				write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
				return
			}
			format := q.URL.Query().Get("format")
			if format == "" {
				format = "json"
			}
			if format != "json" && format != "csv" {
				write(w, 400, map[string]any{"error": "format must be json or csv"})
				return
			}
			limit := 1000
			if raw := q.URL.Query().Get("limit"); raw != "" {
				n, err := strconv.Atoi(raw)
				if err != nil || n < 1 || n > 5000 {
					write(w, 400, map[string]any{"error": "limit must be between 1 and 5000"})
					return
				}
				limit = n
			}
			rows := make([]Edition, 0)
			for _, edition := range api.editions {
				if term == "" || strings.Contains(strings.ToLower(edition.Title), strings.ToLower(term)) || strings.Contains(strings.ToLower(edition.SourceID), strings.ToLower(term)) {
					rows = append(rows, edition)
				}
			}
			total := len(rows)
			truncated := total > limit
			if truncated {
				rows = rows[:limit]
			}
			if format == "json" {
				write(w, 200, map[string]any{"data": rows, "total": total, "exported": len(rows), "truncated": truncated, "filters": map[string]string{"q": term}, "snapshot": api.snapshot, "methodology_version": "edition-metadata-v1"})
				return
			}
			w.Header().Set("Content-Type", "text/csv; charset=utf-8")
			w.Header().Set("Content-Disposition", "attachment; filename=edition-metadata.csv")
			w.Header().Set("X-Snapshot", api.snapshot)
			w.Header().Set("X-Export-Total", strconv.Itoa(total))
			w.Header().Set("X-Exported-Records", strconv.Itoa(len(rows)))
			w.Header().Set("X-Export-Truncated", strconv.FormatBool(truncated))
			w.Header().Set("X-Export-Filter-Q", url.QueryEscape(term))
			w.Header().Set("X-Methodology-Version", "edition-metadata-v1")
			writer := csv.NewWriter(w)
			_ = writer.Write([]string{"edition_id", "work_id", "title", "publication_date", "languages", "contributions", "translation_of", "translated_from", "translator_credit_candidates"})
			for _, edition := range rows {
				values := []any{edition.PublicationDate, edition.Languages, edition.Contributions, edition.TranslationOf, edition.TranslatedFrom, edition.TranslatorCreditCandidates}
				encoded := make([]string, len(values))
				for i, value := range values {
					b, err := json.Marshal(value)
					if err == nil && value != nil {
						encoded[i] = string(b)
					}
				}
				_ = writer.Write([]string{csvSafe(edition.SourceID), csvSafe(edition.WorkSourceID), csvSafe(edition.Title), csvSafe(encoded[0]), csvSafe(encoded[1]), csvSafe(encoded[2]), csvSafe(encoded[3]), csvSafe(encoded[4]), csvSafe(encoded[5])})
			}
			writer.Flush()
			if err := writer.Error(); err != nil {
				// The client may have disconnected; the response cannot be changed after streaming starts.
				slog.Warn("edition export interrupted", "error", err)
			}
		})
		r.Get("/translators", func(w http.ResponseWriter, q *http.Request) {
			term := strings.ToLower(strings.TrimSpace(q.URL.Query().Get("q")))
			if len(term) > 200 {
				write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
				return
			}
			type translator struct {
				Name             string              `json:"name_as_recorded"`
				CandidateCredits int                 `json:"candidate_credits"`
				Editions         []map[string]string `json:"source_editions"`
				Status           string              `json:"identity_status"`
			}
			byName := map[string]*translator{}
			for _, edition := range api.editions {
				for _, credit := range edition.TranslatorCreditCandidates {
					name := strings.TrimSpace(credit.Name)
					if name == "" || term != "" && !strings.Contains(strings.ToLower(name), term) {
						continue
					}
					item := byName[name]
					if item == nil {
						item = &translator{Name: name, Status: "unresolved_source_attributed_candidate"}
						byName[name] = item
					}
					item.CandidateCredits++
					item.Editions = append(item.Editions, map[string]string{"edition_id": edition.SourceID, "edition_title": edition.Title, "work_id": edition.WorkSourceID, "method": credit.Method})
				}
			}
			rows := make([]translator, 0, len(byName))
			for _, v := range byName {
				rows = append(rows, *v)
			}
			sort.Slice(rows, func(i, j int) bool {
				if rows[i].CandidateCredits == rows[j].CandidateCredits {
					return rows[i].Name < rows[j].Name
				}
				return rows[i].CandidateCredits > rows[j].CandidateCredits
			})
			write(w, 200, map[string]any{"data": rows, "total": len(rows), "snapshot": api.snapshot, "note": "Names are source-attributed candidates, not deduplicated or verified person identities."})
		})
		r.Get("/languages", func(w http.ResponseWriter, _ *http.Request) {
			counts := map[string]int{}
			for _, edition := range api.editions {
				for _, language := range edition.Languages {
					if language != "" {
						counts[language]++
					}
				}
			}
			type row struct {
				Language       string `json:"language"`
				EditionRecords int    `json:"edition_records"`
			}
			rows := make([]row, 0, len(counts))
			for code, count := range counts {
				rows = append(rows, row{code, count})
			}
			sort.Slice(rows, func(i, j int) bool {
				if rows[i].EditionRecords == rows[j].EditionRecords {
					return rows[i].Language < rows[j].Language
				}
				return rows[i].EditionRecords > rows[j].EditionRecords
			})
			write(w, 200, map[string]any{"data": rows, "measure": "edition records carrying this language code; not translation counts or flows", "snapshot": api.snapshot})
		})
		r.Get("/search", func(w http.ResponseWriter, q *http.Request) {
			term := q.URL.Query().Get("q")
			if len(term) > 200 {
				write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
				return
			}
			matches := filter(api.works, term)
			if len(matches) > 50 {
				matches = matches[:50]
			}
			write(w, 200, map[string]any{"data": matches, "query": term, "snapshot": api.snapshot})
		})
	})
	return r
}
func loadEditions(path string) ([]Edition, error) {
	f, e := os.Open(path)
	if e != nil {
		return nil, e
	}
	defer f.Close()
	out := []Edition{}
	s := bufio.NewScanner(f)
	s.Buffer(make([]byte, 64*1024), 4*1024*1024)
	for s.Scan() {
		var v Edition
		if e = json.Unmarshal(s.Bytes(), &v); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, s.Err()
}
func normalizeGraphTitle(value string) string {
	var b strings.Builder
	space := false
	for _, r := range strings.ToLower(strings.TrimSpace(value)) {
		if unicode.IsLetter(r) || unicode.IsNumber(r) {
			b.WriteRune(r)
			space = false
		} else if !space {
			b.WriteByte(' ')
			space = true
		}
	}
	return strings.TrimSpace(b.String())
}
func isLoopbackOrigin(origin string) bool {
	u, err := url.Parse(origin)
	if err != nil {
		return false
	}
	host := u.Hostname()
	return u.Scheme == "http" && (host == "localhost" || host == "127.0.0.1" || host == "::1")
}
func filter(all []Work, q string) []Work {
	if strings.TrimSpace(q) == "" {
		return all
	}
	q = strings.ToLower(strings.TrimSpace(q))
	out := []Work{}
	for _, w := range all {
		if strings.Contains(strings.ToLower(w.Title), q) || strings.Contains(strings.ToLower(w.SourceID), q) {
			out = append(out, w)
		}
	}
	return out
}
func write(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}
func hasSourceValue(value any) bool {
	switch typed := value.(type) {
	case nil:
		return false
	case string:
		return strings.TrimSpace(typed) != ""
	case []any:
		return len(typed) > 0
	case map[string]any:
		return len(typed) > 0
	default:
		return true
	}
}
func csvSafe(value string) string {
	trimmed := strings.TrimLeft(value, " \t\r\n")
	if trimmed == "" {
		return value
	}
	switch trimmed[0] {
	case '=', '+', '-', '@', '\t', '\r':
		return "'" + value
	default:
		return value
	}
}
func env(k, f string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return f
}
