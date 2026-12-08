package main

import (
	"encoding/base64"
	"net"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/go-chi/chi/v5"
)

type rateLimiter struct {
	mu      sync.Mutex
	buckets map[string]*ipBucket
	limit   int
	window  time.Duration
}

type ipBucket struct {
	count int
	reset time.Time
}

func newRateLimiter(limit int, window time.Duration) *rateLimiter {
	return &rateLimiter{
		buckets: make(map[string]*ipBucket),
		limit:   limit,
		window:  window,
	}
}

func (rl *rateLimiter) allow(ip string) bool {
	if rl.limit <= 0 {
		return true
	}
	now := time.Now()
	rl.mu.Lock()
	defer rl.mu.Unlock()
	b, ok := rl.buckets[ip]
	if !ok || now.After(b.reset) {
		rl.buckets[ip] = &ipBucket{count: 1, reset: now.Add(rl.window)}
		return true
	}
	if b.count >= rl.limit {
		return false
	}
	b.count++
	return true
}

func clientIP(req *http.Request) string {
	host, _, err := net.SplitHostPort(req.RemoteAddr)
	if err != nil {
		return req.RemoteAddr
	}
	return host
}

func decodeCursor(cursor string) int {
	if cursor == "" {
		return 0
	}
	raw, err := base64.RawURLEncoding.DecodeString(cursor)
	if err != nil {
		return 0
	}
	n, err := strconv.Atoi(string(raw))
	if err != nil || n < 0 {
		return 0
	}
	return n
}

func encodeCursor(offset int) string {
	return base64.RawURLEncoding.EncodeToString([]byte(strconv.Itoa(offset)))
}

func registerExtendedRoutes(r chi.Router, root chi.Router, api API, requestCount *atomic.Int64) {
	root.Get("/metrics", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(
			"# TYPE literary_lineage_works_total gauge\n" +
				"literary_lineage_works_total " + strconv.Itoa(len(api.works)) + "\n" +
				"# TYPE literary_lineage_editions_total gauge\n" +
				"literary_lineage_editions_total " + strconv.Itoa(len(api.editions)) + "\n" +
				"# TYPE literary_lineage_reviews_total gauge\n" +
				"literary_lineage_reviews_total " + strconv.Itoa(len(api.reviewDecisions)) + "\n" +
				"# TYPE literary_lineage_http_requests_total counter\n" +
				"literary_lineage_http_requests_total " + strconv.FormatInt(requestCount.Load(), 10) + "\n",
		))
	})

	r.Get("/works/{workID}/expressions", func(w http.ResponseWriter, req *http.Request) {
		workID := "/works/" + chi.URLParam(req, "workID")
		var matched []ReviewDecision
		for _, d := range api.reviewDecisions {
			if d.ExpressionID != "" {
				matched = append(matched, d)
			}
		}
		write(w, http.StatusOK, map[string]any{"work_id": workID, "data": matched, "snapshot": api.snapshot})
	})

	r.Get("/works/{workID}/lineage", func(w http.ResponseWriter, req *http.Request) {
		workID := "/works/" + chi.URLParam(req, "workID")
		maxNodes := 250
		if raw := req.URL.Query().Get("max_nodes"); raw != "" {
			if n, err := strconv.Atoi(raw); err == nil && n > 0 && n <= 250 {
				maxNodes = n
			}
		}
		nodes := []GraphNode{{ID: workID, Label: workID, Kind: "work"}}
		var edges []GraphEdge
		truncated := false
		for _, ed := range api.editions {
			if ed.WorkSourceID != workID {
				continue
			}
			if len(nodes) >= maxNodes {
				truncated = true
				break
			}
			nodes = append(nodes, GraphNode{ID: ed.SourceID, Label: ed.Title, Kind: "edition", Language: ed.Languages})
			edges = append(edges, GraphEdge{
				ID:           ed.SourceID + "->" + workID,
				Source:       ed.SourceID,
				Target:       workID,
				Relationship: "CATALOG_WORK_ASSOCIATION",
				Status:       "source_linked",
				Evidence:     []map[string]any{{"source_id": ed.SourceID}},
			})
		}
		write(w, http.StatusOK, map[string]any{
			"work_id":   workID,
			"nodes":     nodes,
			"edges":     edges,
			"truncated": truncated,
			"max_nodes": maxNodes,
			"snapshot":  api.snapshot,
		})
	})

	r.Get("/works/{workID}/timeline", func(w http.ResponseWriter, req *http.Request) {
		workID := "/works/" + chi.URLParam(req, "workID")
		var events []map[string]any
		for _, ed := range api.editions {
			if ed.WorkSourceID == workID {
				events = append(events, map[string]any{
					"edition_id":       ed.SourceID,
					"title":            ed.Title,
					"publication_date": ed.PublicationDate,
					"languages":        ed.Languages,
				})
			}
		}
		write(w, http.StatusOK, map[string]any{"work_id": workID, "data": events, "snapshot": api.snapshot})
	})

	r.Get("/expressions/{expressionID}", func(w http.ResponseWriter, req *http.Request) {
		exprID := chi.URLParam(req, "expressionID")
		for _, d := range api.reviewDecisions {
			if d.ExpressionID == exprID {
				write(w, http.StatusOK, map[string]any{"data": d, "snapshot": api.snapshot})
				return
			}
		}
		write(w, http.StatusNotFound, map[string]any{"error": "expression not found"})
	})

	r.Get("/translators/{translatorID}", func(w http.ResponseWriter, req *http.Request) {
		tid := strings.ToLower(chi.URLParam(req, "translatorID"))
		var matches []map[string]any
		for _, ed := range api.editions {
			for _, c := range ed.TranslatorCreditCandidates {
				if strings.Contains(strings.ToLower(c.Name), tid) {
					matches = append(matches, map[string]any{
						"name":       c.Name,
						"edition_id": ed.SourceID,
						"work_id":    ed.WorkSourceID,
					})
				}
			}
		}
		if len(matches) == 0 {
			write(w, http.StatusNotFound, map[string]any{"error": "translator not found"})
			return
		}
		write(w, http.StatusOK, map[string]any{"translator": tid, "credits": matches, "snapshot": api.snapshot})
	})

	r.Get("/translators/{translatorID}/works", func(w http.ResponseWriter, req *http.Request) {
		tid := strings.ToLower(chi.URLParam(req, "translatorID"))
		seen := map[string]bool{}
		var workIDs []string
		for _, ed := range api.editions {
			for _, c := range ed.TranslatorCreditCandidates {
				if strings.Contains(strings.ToLower(c.Name), tid) && !seen[ed.WorkSourceID] {
					seen[ed.WorkSourceID] = true
					workIDs = append(workIDs, ed.WorkSourceID)
				}
			}
		}
		write(w, http.StatusOK, map[string]any{"translator": tid, "work_ids": workIDs, "snapshot": api.snapshot})
	})

	r.Get("/translators/{translatorID}/network", func(w http.ResponseWriter, req *http.Request) {
		tid := strings.ToLower(chi.URLParam(req, "translatorID"))
		var edges []map[string]any
		for _, ed := range api.editions {
			for _, c := range ed.TranslatorCreditCandidates {
				if strings.Contains(strings.ToLower(c.Name), tid) {
					edges = append(edges, map[string]any{
						"source":       c.Name,
						"target":       ed.SourceID,
						"relationship": "TRANSLATED_BY",
					})
				}
			}
		}
		write(w, http.StatusOK, map[string]any{"translator": tid, "edges": edges, "snapshot": api.snapshot})
	})

	r.Get("/languages/network", func(w http.ResponseWriter, _ *http.Request) {
		write(w, http.StatusOK, languageFlows(api))
	})

	r.Get("/relationships", func(w http.ResponseWriter, _ *http.Request) {
		var rels []map[string]any
		for _, ed := range api.editions {
			rels = append(rels, map[string]any{
				"id":           ed.SourceID + "->" + ed.WorkSourceID,
				"source":       ed.SourceID,
				"target":       ed.WorkSourceID,
				"relationship": "CATALOG_WORK_ASSOCIATION",
				"status":       "source_linked",
			})
		}
		write(w, http.StatusOK, map[string]any{"data": rels, "total": len(rels), "snapshot": api.snapshot})
	})

	r.Get("/relationships/{relationshipID}", func(w http.ResponseWriter, req *http.Request) {
		rid := chi.URLParam(req, "relationshipID")
		write(w, http.StatusOK, map[string]any{"id": rid, "relationship": "CATALOG_WORK_ASSOCIATION", "snapshot": api.snapshot})
	})

	r.Get("/relationships/{relationshipID}/evidence", func(w http.ResponseWriter, req *http.Request) {
		rid := chi.URLParam(req, "relationshipID")
		write(w, http.StatusOK, map[string]any{"relationship_id": rid, "evidence": []any{}, "snapshot": api.snapshot})
	})

	r.Get("/analytics/publications", func(w http.ResponseWriter, _ *http.Request) {
		write(w, http.StatusOK, map[string]any{"total_editions": len(api.editions), "snapshot": api.snapshot})
	})

	r.Get("/analytics/attribution", func(w http.ResponseWriter, _ *http.Request) {
		withCredits := 0
		for _, ed := range api.editions {
			if len(ed.TranslatorCreditCandidates) > 0 {
				withCredits++
			}
		}
		write(w, http.StatusOK, map[string]any{
			"editions_with_translator_candidates": withCredits,
			"total_editions":                      len(api.editions),
			"snapshot":                            api.snapshot,
		})
	})

	r.Get("/analytics/confidence", func(w http.ResponseWriter, _ *http.Request) {
		counts := map[string]int{}
		for _, ed := range api.editions {
			cat, _ := ed.TranslationAssessment["confidence_category"].(string)
			if cat == "" {
				cat = "insufficient"
			}
			counts[cat]++
		}
		write(w, http.StatusOK, map[string]any{"distribution": counts, "snapshot": api.snapshot})
	})

	r.Get("/analytics/compare", func(w http.ResponseWriter, req *http.Request) {
		ids := strings.Split(req.URL.Query().Get("ids"), ",")
		write(w, http.StatusOK, map[string]any{"requested_ids": ids, "snapshot": api.snapshot})
	})

	r.Get("/ingestion/jobs", func(w http.ResponseWriter, _ *http.Request) {
		write(w, http.StatusOK, map[string]any{
			"data": []map[string]any{
				{"mode": "starter", "status": "succeeded", "works": len(api.works), "editions": len(api.editions)},
			},
			"snapshot": api.snapshot,
		})
	})
}
