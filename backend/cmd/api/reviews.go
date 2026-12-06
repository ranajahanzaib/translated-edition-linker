package main

import (
	"bufio"
	cryptorand "crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/go-chi/chi/v5"
)

type ReviewCandidate struct {
	ID                         string            `json:"id"`
	EditionID                  string            `json:"edition_id"`
	EditionTitle               string            `json:"edition_title"`
	EditionPublicationDate     any               `json:"edition_publication_date"`
	EditionLanguages           []string          `json:"edition_languages"`
	EditionCredits             []CreditCandidate `json:"edition_translator_credit_candidates"`
	TranslationAssessment      map[string]any    `json:"translation_assessment"`
	SourceWorkID               string            `json:"source_work_id"`
	SourceWorkTitle            string            `json:"source_work_title"`
	TargetWorkID               string            `json:"target_work_id"`
	TargetTitle                string            `json:"target_title"`
	TargetFirstPublicationDate any               `json:"target_first_publication_date"`
	TargetAuthors              []any             `json:"target_authors"`
	Assertion                  string            `json:"source_assertion"`
	MatchingFeature            string            `json:"matching_feature"`
	Evidence                   []map[string]any  `json:"evidence"`
	LatestDecision             *ReviewDecision   `json:"latest_decision,omitempty"`
	HistoryCount               int               `json:"history_count"`
	ExpressionID               string            `json:"expression_id,omitempty"`
}

type ExpressionGroup struct {
	ID         string   `json:"id"`
	WorkID     string   `json:"work_id"`
	Languages  []string `json:"languages"`
	EditionIDs []string `json:"edition_ids"`
	Status     string   `json:"status"`
}

type ReviewDecision struct {
	CandidateID  string    `json:"candidate_id"`
	Action       string    `json:"action"`
	Relationship string    `json:"relationship,omitempty"`
	Reason       string    `json:"reason"`
	Reviewer     string    `json:"reviewer"`
	ExpressionID string    `json:"expression_id,omitempty"`
	CreatedAt    time.Time `json:"created_at"`
}

type ReviewDecisionRequest struct {
	Action       string `json:"action"`
	Relationship string `json:"relationship,omitempty"`
	ExpressionID string `json:"expression_id,omitempty"`
	Reason       string `json:"reason"`
}

func reviewCandidateID(editionID, targetWorkID string) string {
	sum := sha256.Sum256([]byte(editionID + "\n" + targetWorkID))
	return hex.EncodeToString(sum[:16])
}

func validateReviewDecision(decision ReviewDecision) error {
	if len(decision.CandidateID) != 32 {
		return errors.New("review decision has an invalid candidate ID")
	}
	if _, err := hex.DecodeString(decision.CandidateID); err != nil {
		return errors.New("review decision has an invalid candidate ID")
	}
	if decision.CreatedAt.IsZero() || strings.TrimSpace(decision.Reviewer) == "" || len(decision.Reason) < 5 || len(decision.Reason) > 2000 {
		return errors.New("review decision is missing a timestamp, reviewer, or valid rationale")
	}
	switch decision.Action {
	case "accept":
		if decision.Relationship != "" {
			return errors.New("accept decisions cannot include a relationship label")
		}
		if decision.ExpressionID != "" && !validUUID(decision.ExpressionID) {
			return errors.New("expression ID must be a UUID")
		}
	case "reject", "keep_separate", "mark_unresolved":
		if decision.Relationship != "" || decision.ExpressionID != "" {
			return errors.New("this decision cannot include a relationship label or expression ID")
		}
	case "reclassify":
		allowed := map[string]bool{"ordinary_edition": true, "reprint": true, "revision": true, "abridgement": true, "adaptation": true, "bilingual": true, "compilation": true}
		if !allowed[decision.Relationship] {
			return errors.New("review decision has an unsupported relationship label")
		}
	default:
		return errors.New("review decision has an unsupported action")
	}
	return nil
}

func newExpressionID() (string, error) {
	var value [16]byte
	if _, err := cryptorand.Read(value[:]); err != nil {
		return "", err
	}
	value[6] = (value[6] & 0x0f) | 0x40
	value[8] = (value[8] & 0x3f) | 0x80
	hexValue := hex.EncodeToString(value[:])
	return hexValue[:8] + "-" + hexValue[8:12] + "-" + hexValue[12:16] + "-" + hexValue[16:20] + "-" + hexValue[20:], nil
}

func validUUID(value string) bool {
	if len(value) != 36 || value[8] != '-' || value[13] != '-' || value[18] != '-' || value[23] != '-' {
		return false
	}
	_, err := hex.DecodeString(strings.ReplaceAll(value, "-", ""))
	return err == nil
}

func languageSet(values []string) []string {
	set := map[string]bool{}
	for _, value := range values {
		if value = strings.TrimSpace(value); value != "" {
			set[value] = true
		}
	}
	result := make([]string, 0, len(set))
	for value := range set {
		result = append(result, value)
	}
	sort.Strings(result)
	return result
}

func sameLanguages(left, right []string) bool {
	a, b := languageSet(left), languageSet(right)
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func (api API) expressionGroups() []ExpressionGroup {
	byID := map[string]*ExpressionGroup{}
	for _, candidate := range api.reviewCandidates() {
		decision := candidate.LatestDecision
		if decision == nil || decision.Action != "accept" || !validUUID(decision.ExpressionID) {
			continue
		}
		group := byID[decision.ExpressionID]
		if group == nil {
			group = &ExpressionGroup{ID: decision.ExpressionID, WorkID: candidate.TargetWorkID, Languages: languageSet(candidate.EditionLanguages), Status: "reviewed_translation_expression"}
			byID[group.ID] = group
		}
		if group.WorkID != candidate.TargetWorkID || !sameLanguages(group.Languages, candidate.EditionLanguages) {
			continue
		}
		group.EditionIDs = append(group.EditionIDs, candidate.EditionID)
	}
	groups := make([]ExpressionGroup, 0, len(byID))
	for _, group := range byID {
		sort.Strings(group.EditionIDs)
		groups = append(groups, *group)
	}
	sort.Slice(groups, func(i, j int) bool { return groups[i].ID < groups[j].ID })
	return groups
}

func (api API) reviewCandidates() []ReviewCandidate {
	byTitle := make(map[string][]Work, len(api.works))
	workByID := make(map[string]Work, len(api.works))
	for _, work := range api.works {
		workByID[work.SourceID] = work
		if title := normalizeGraphTitle(work.Title); title != "" {
			byTitle[title] = append(byTitle[title], work)
		}
	}
	decisionsByCandidate := make(map[string][]ReviewDecision)
	for _, decision := range api.reviewHistory() {
		decisionsByCandidate[decision.CandidateID] = append(decisionsByCandidate[decision.CandidateID], decision)
	}
	candidates := make([]ReviewCandidate, 0)
	for _, edition := range api.editions {
		assertion, ok := edition.TranslationOf.(string)
		if !ok || strings.TrimSpace(assertion) == "" {
			continue
		}
		matches := byTitle[normalizeGraphTitle(assertion)]
		if len(matches) != 1 {
			continue
		}
		target := matches[0]
		if target.SourceID == edition.WorkSourceID {
			continue
		}
		id := reviewCandidateID(edition.SourceID, target.SourceID)
		history := decisionsByCandidate[id]
		candidate := ReviewCandidate{
			ID:                         id,
			EditionID:                  edition.SourceID,
			EditionTitle:               edition.Title,
			EditionPublicationDate:     edition.PublicationDate,
			EditionLanguages:           edition.Languages,
			EditionCredits:             edition.TranslatorCreditCandidates,
			TranslationAssessment:      edition.TranslationAssessment,
			SourceWorkID:               edition.WorkSourceID,
			SourceWorkTitle:            workByID[edition.WorkSourceID].Title,
			TargetWorkID:               target.SourceID,
			TargetTitle:                target.Title,
			TargetFirstPublicationDate: target.FirstPublishDate,
			TargetAuthors:              target.Authors,
			Assertion:                  assertion,
			MatchingFeature:            "Normalized title equality between the source translation_of assertion and one work title.",
			Evidence:                   []map[string]any{{"source_id": edition.SourceID, "field": "translation_of", "value": assertion}, {"source_id": target.SourceID, "field": "title", "value": target.Title}},
			HistoryCount:               len(history),
		}
		if len(history) > 0 {
			latest := history[len(history)-1]
			candidate.LatestDecision = &latest
			if latest.Action == "accept" {
				candidate.ExpressionID = latest.ExpressionID
			}
		}
		candidates = append(candidates, candidate)
	}
	sort.Slice(candidates, func(i, j int) bool { return candidates[i].ID < candidates[j].ID })
	return candidates
}

func (api API) reviewHistory() []ReviewDecision {
	if api.reviewPath != "" {
		if decisions, err := loadReviewDecisions(api.reviewPath); err == nil {
			return decisions
		}
	}
	return api.reviewDecisions
}

func loadReviewDecisions(path string) ([]ReviewDecision, error) {
	if path == "" {
		return nil, nil
	}
	f, err := os.Open(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	defer f.Close()
	out := make([]ReviewDecision, 0)
	scanner := bufio.NewScanner(f)
	scanner.Buffer(make([]byte, 64*1024), 1024*1024)
	for scanner.Scan() {
		var decision ReviewDecision
		if err := json.Unmarshal(scanner.Bytes(), &decision); err != nil {
			return nil, fmt.Errorf("decode review history: %w", err)
		}
		if err := validateReviewDecision(decision); err != nil {
			return nil, fmt.Errorf("invalid review history record: %w", err)
		}
		out = append(out, decision)
	}
	return out, scanner.Err()
}

func appendReviewDecision(path string, decision ReviewDecision) error {
	if path == "" {
		return errors.New("review decision storage is not configured")
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	file, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	if err := file.Chmod(0o600); err != nil {
		_ = file.Close()
		return err
	}
	encoder := json.NewEncoder(file)
	encodeErr := encoder.Encode(decision)
	syncErr := file.Sync()
	closeErr := file.Close()
	if encodeErr != nil {
		return encodeErr
	}
	if syncErr != nil {
		return syncErr
	}
	return closeErr
}

func (api API) registerReviewRoutes(r chi.Router) {
	r.Get("/expressions", func(w http.ResponseWriter, q *http.Request) {
		workID := strings.TrimSpace(q.URL.Query().Get("work_id"))
		if len(workID) > 200 {
			write(w, http.StatusBadRequest, map[string]any{"error": "work_id must be 200 characters or fewer"})
			return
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
		groups := current.expressionGroups()
		rows := make([]ExpressionGroup, 0, len(groups))
		for _, group := range groups {
			if workID == "" || group.WorkID == workID {
				rows = append(rows, group)
			}
		}
		write(w, http.StatusOK, map[string]any{"data": rows, "total": len(rows), "snapshot": api.snapshot, "methodology": "Expressions group editions only after an authenticated reviewer assigns them to the same work and exact language set. Other editions remain unresolved."})
	})
	r.Get("/reviews", func(w http.ResponseWriter, q *http.Request) {
		status := q.URL.Query().Get("status")
		if status == "" {
			status = "open"
		}
		if status != "open" && status != "reviewed" && status != "all" {
			write(w, http.StatusBadRequest, map[string]any{"error": "status must be open, reviewed, or all"})
			return
		}
		limit := 100
		if raw := q.URL.Query().Get("limit"); raw != "" {
			n, err := strconv.Atoi(raw)
			if err != nil || n < 1 || n > 500 {
				write(w, http.StatusBadRequest, map[string]any{"error": "limit must be between 1 and 500"})
				return
			}
			limit = n
		}
		offset := 0
		if raw := q.URL.Query().Get("offset"); raw != "" {
			n, err := strconv.Atoi(raw)
			if err != nil || n < 0 || n > 10000 {
				write(w, http.StatusBadRequest, map[string]any{"error": "offset must be between 0 and 10000"})
				return
			}
			offset = n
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
		candidates := current.reviewCandidates()
		filtered := make([]ReviewCandidate, 0, len(candidates))
		for _, candidate := range candidates {
			reviewed := candidate.LatestDecision != nil
			if status == "open" && reviewed || status == "reviewed" && !reviewed {
				continue
			}
			filtered = append(filtered, candidate)
		}
		total := len(filtered)
		if offset > total {
			write(w, http.StatusBadRequest, map[string]any{"error": "offset is beyond the matching candidate count"})
			return
		}
		end := min(offset+limit, total)
		page := filtered[offset:end]
		var nextOffset any
		if end < total {
			nextOffset = end
		}
		write(w, http.StatusOK, map[string]any{
			"data": page, "total": total, "exported": len(page), "offset": offset, "next_offset": nextOffset, "truncated": end < total,
			"snapshot":    api.snapshot,
			"methodology": "Candidates derive from unique exact-title translation_of assertions. Any accepted human decision is reported separately and does not alter the source assertion.",
		})
	})

	r.Post("/reviews/{candidateID}/decision", func(w http.ResponseWriter, q *http.Request) {
		if api.reviewToken == "" || api.reviewPath == "" {
			write(w, http.StatusServiceUnavailable, map[string]any{"error": "review decisions are not configured"})
			return
		}
		authorization := strings.TrimSpace(q.Header.Get("Authorization"))
		provided := strings.TrimSpace(strings.TrimPrefix(authorization, "Bearer "))
		if !strings.HasPrefix(authorization, "Bearer ") || subtle.ConstantTimeCompare([]byte(provided), []byte(api.reviewToken)) != 1 {
			write(w, http.StatusUnauthorized, map[string]any{"error": "valid bearer token required"})
			return
		}
		decisions, err := loadReviewDecisions(api.reviewPath)
		if err != nil {
			write(w, http.StatusInternalServerError, map[string]any{"error": "unable to load review history"})
			return
		}
		current := api
		current.reviewDecisions = decisions
		current.reviewPath = ""
		candidateID := chi.URLParam(q, "candidateID")
		var candidate *ReviewCandidate
		for _, item := range current.reviewCandidates() {
			if item.ID == candidateID {
				copy := item
				candidate = &copy
				break
			}
		}
		if candidate == nil {
			write(w, http.StatusNotFound, map[string]any{"error": "review candidate not found"})
			return
		}
		q.Body = http.MaxBytesReader(w, q.Body, 16*1024)
		var request ReviewDecisionRequest
		decoder := json.NewDecoder(q.Body)
		decoder.DisallowUnknownFields()
		if err := decoder.Decode(&request); err != nil {
			write(w, http.StatusBadRequest, map[string]any{"error": "invalid review decision body"})
			return
		}
		var trailing any
		if err := decoder.Decode(&trailing); err != io.EOF {
			write(w, http.StatusBadRequest, map[string]any{"error": "review decision body must contain one JSON object"})
			return
		}
		request.Action = strings.TrimSpace(request.Action)
		request.Relationship = strings.TrimSpace(request.Relationship)
		request.ExpressionID = strings.TrimSpace(request.ExpressionID)
		request.Reason = strings.TrimSpace(request.Reason)
		if request.Action == "accept" {
			if request.ExpressionID == "" {
				expressionID, err := newExpressionID()
				if err != nil {
					write(w, http.StatusInternalServerError, map[string]any{"error": "unable to create expression identifier"})
					return
				}
				request.ExpressionID = expressionID
			} else {
				if !validUUID(request.ExpressionID) {
					write(w, http.StatusBadRequest, map[string]any{"error": "expression_id must identify an existing reviewed expression"})
					return
				}
				found := false
				for _, group := range current.expressionGroups() {
					if group.ID == request.ExpressionID && group.WorkID == candidate.TargetWorkID && sameLanguages(group.Languages, candidate.EditionLanguages) {
						found = true
						break
					}
				}
				if !found {
					write(w, http.StatusBadRequest, map[string]any{"error": "expression_id must identify an existing expression for the same work and exact language set"})
					return
				}
			}
		}
		decision := ReviewDecision{CandidateID: candidateID, Action: request.Action, Relationship: request.Relationship, ExpressionID: request.ExpressionID, Reason: request.Reason, Reviewer: "authenticated_local_reviewer", CreatedAt: time.Now().UTC()}
		if err := validateReviewDecision(decision); err != nil {
			write(w, http.StatusBadRequest, map[string]any{"error": "action, reason (5–2000 characters), or relationship is invalid"})
			return
		}
		if err := appendReviewDecision(api.reviewPath, decision); err != nil {
			write(w, http.StatusInternalServerError, map[string]any{"error": "unable to save review decision"})
			return
		}
		write(w, http.StatusCreated, map[string]any{"data": decision, "candidate_id": candidateID, "history_is_append_only": true})
	})
}
