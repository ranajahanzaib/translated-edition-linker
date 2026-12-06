package main

import (
	"encoding/csv"
	"encoding/json"
	"log/slog"
	"net/http"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/go-chi/chi/v5"
)

type attributionExportRow struct {
	EditionID    string         `json:"edition_id"`
	EditionTitle string         `json:"edition_title"`
	WorkID       string         `json:"work_id,omitempty"`
	WorkTitle    string         `json:"work_title,omitempty"`
	Name         string         `json:"name_as_recorded"`
	Role         any            `json:"role_as_recorded,omitempty"`
	Method       string         `json:"extraction_method"`
	Confidence   string         `json:"confidence_category"`
	Evidence     map[string]any `json:"evidence"`
	Status       string         `json:"identity_status"`
}

type timelineExportRow struct {
	EditionID       string   `json:"edition_id"`
	EditionTitle    string   `json:"edition_title"`
	WorkID          string   `json:"work_id,omitempty"`
	WorkTitle       string   `json:"work_title,omitempty"`
	PublicationDate any      `json:"publication_date"`
	DatePrecision   string   `json:"date_precision"`
	Languages       []string `json:"languages"`
	Snapshot        string   `json:"snapshot"`
}

func registerAnalyticsExportRoutes(r chi.Router, api API) {
	r.Get("/exports/attribution", func(w http.ResponseWriter, req *http.Request) {
		format, limit, ok := exportOptions(w, req)
		if !ok {
			return
		}
		term := strings.TrimSpace(req.URL.Query().Get("q"))
		if len(term) > 200 {
			write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
			return
		}
		works := make(map[string]string, len(api.works))
		for _, work := range api.works {
			works[work.SourceID] = work.Title
		}
		rows := make([]attributionExportRow, 0)
		for _, edition := range api.editions {
			for _, credit := range edition.TranslatorCreditCandidates {
				if term != "" && !strings.Contains(strings.ToLower(credit.Name), strings.ToLower(term)) && !strings.Contains(strings.ToLower(edition.Title), strings.ToLower(term)) {
					continue
				}
				rows = append(rows, attributionExportRow{EditionID: edition.SourceID, EditionTitle: edition.Title, WorkID: edition.WorkSourceID, WorkTitle: works[edition.WorkSourceID], Name: credit.Name, Role: credit.Role, Method: credit.Method, Confidence: credit.Confidence, Evidence: credit.Evidence, Status: "unresolved_source_attributed_candidate"})
			}
		}
		sort.Slice(rows, func(i, j int) bool {
			if rows[i].EditionID == rows[j].EditionID {
				return rows[i].Name < rows[j].Name
			}
			return rows[i].EditionID < rows[j].EditionID
		})
		total := len(rows)
		if len(rows) > limit {
			rows = rows[:limit]
		}
		meta := map[string]any{"total": total, "exported": len(rows), "truncated": total > len(rows), "filters": map[string]string{"q": term}, "snapshot": api.snapshot, "methodology_version": "source-credit-candidates-v1", "note": "Rows preserve source-attributed credit candidates. They do not verify a translator role or person identity."}
		if format == "json" {
			meta["data"] = rows
			write(w, 200, meta)
			return
		}
		beginCSV(w, "attribution-report.csv", api.snapshot, total, len(rows), total > len(rows), "source-credit-candidates-v1")
		cw := csv.NewWriter(w)
		_ = cw.Write([]string{"edition_id", "edition_title", "work_id", "work_title", "name_as_recorded", "role_as_recorded", "extraction_method", "confidence_category", "identity_status", "evidence"})
		for _, row := range rows {
			role := jsonCell(row.Role)
			evidence := jsonCell(row.Evidence)
			_ = cw.Write([]string{csvSafe(row.EditionID), csvSafe(row.EditionTitle), csvSafe(row.WorkID), csvSafe(row.WorkTitle), csvSafe(row.Name), csvSafe(role), csvSafe(row.Method), csvSafe(row.Confidence), row.Status, csvSafe(evidence)})
		}
		finishCSV(w, cw, "attribution export")
	})
	r.Get("/exports/timeline", func(w http.ResponseWriter, req *http.Request) {
		format, limit, ok := exportOptions(w, req)
		if !ok {
			return
		}
		term := strings.TrimSpace(req.URL.Query().Get("q"))
		if len(term) > 200 {
			write(w, 400, map[string]any{"error": "query must be 200 characters or fewer"})
			return
		}
		works := make(map[string]string, len(api.works))
		for _, work := range api.works {
			works[work.SourceID] = work.Title
		}
		rows := make([]timelineExportRow, 0)
		for _, edition := range api.editions {
			if term != "" && !strings.Contains(strings.ToLower(edition.Title), strings.ToLower(term)) && !strings.Contains(strings.ToLower(edition.SourceID), strings.ToLower(term)) {
				continue
			}
			rows = append(rows, timelineExportRow{EditionID: edition.SourceID, EditionTitle: edition.Title, WorkID: edition.WorkSourceID, WorkTitle: works[edition.WorkSourceID], PublicationDate: edition.PublicationDate, DatePrecision: sourceDatePrecision(edition.PublicationDate), Languages: edition.Languages, Snapshot: api.snapshot})
		}
		sort.Slice(rows, func(i, j int) bool {
			a, b := sourceYear(rows[i].PublicationDate), sourceYear(rows[j].PublicationDate)
			if a != b {
				if a == 0 {
					return false
				}
				if b == 0 {
					return true
				}
				return a < b
			}
			return rows[i].EditionID < rows[j].EditionID
		})
		total := len(rows)
		if len(rows) > limit {
			rows = rows[:limit]
		}
		meta := map[string]any{"total": total, "exported": len(rows), "truncated": total > len(rows), "filters": map[string]string{"q": term}, "snapshot": api.snapshot, "methodology_version": "source-publication-dates-v1", "note": "Source publication-date values and their recorded precision are preserved. They are not verified translation milestones."}
		if format == "json" {
			meta["data"] = rows
			write(w, 200, meta)
			return
		}
		beginCSV(w, "publication-timeline.csv", api.snapshot, total, len(rows), total > len(rows), "source-publication-dates-v1")
		cw := csv.NewWriter(w)
		_ = cw.Write([]string{"edition_id", "edition_title", "work_id", "work_title", "publication_date_source_value", "date_precision", "languages", "snapshot"})
		for _, row := range rows {
			_ = cw.Write([]string{csvSafe(row.EditionID), csvSafe(row.EditionTitle), csvSafe(row.WorkID), csvSafe(row.WorkTitle), csvSafe(jsonCell(row.PublicationDate)), row.DatePrecision, csvSafe(jsonCell(row.Languages)), csvSafe(row.Snapshot)})
		}
		finishCSV(w, cw, "timeline export")
	})
}

func exportOptions(w http.ResponseWriter, req *http.Request) (string, int, bool) {
	format := req.URL.Query().Get("format")
	if format == "" {
		format = "json"
	}
	if format != "json" && format != "csv" {
		write(w, 400, map[string]any{"error": "format must be json or csv"})
		return "", 0, false
	}
	limit := 1000
	if raw := req.URL.Query().Get("limit"); raw != "" {
		n, err := strconv.Atoi(raw)
		if err != nil || n < 1 || n > 5000 {
			write(w, 400, map[string]any{"error": "limit must be between 1 and 5000"})
			return "", 0, false
		}
		limit = n
	}
	return format, limit, true
}

func beginCSV(w http.ResponseWriter, filename, snapshot string, total, exported int, truncated bool, method string) {
	w.Header().Set("Content-Type", "text/csv; charset=utf-8")
	w.Header().Set("Content-Disposition", "attachment; filename="+filename)
	w.Header().Set("X-Snapshot", snapshot)
	w.Header().Set("X-Export-Total", strconv.Itoa(total))
	w.Header().Set("X-Exported-Records", strconv.Itoa(exported))
	w.Header().Set("X-Export-Truncated", strconv.FormatBool(truncated))
	w.Header().Set("X-Methodology-Version", method)
}
func finishCSV(_ http.ResponseWriter, cw *csv.Writer, name string) {
	cw.Flush()
	if err := cw.Error(); err != nil {
		slog.Warn("CSV export interrupted", "export", name, "error", err)
	}
}
func jsonCell(value any) string {
	if value == nil {
		return ""
	}
	encoded, err := json.Marshal(value)
	if err != nil {
		return ""
	}
	return string(encoded)
}

var yearPrefix = regexp.MustCompile(`^(?:c\.?\s*|ca\.?\s*|circa\s*)?(\d{4})(?:[-/]\d{2}(?:[-/]\d{2})?)?$`)
var yearAtEnd = regexp.MustCompile(`(\d{4})$`)

var namedDayLayouts = []string{"January 2, 2006", "January 2 2006", "Jan 2, 2006", "Jan 2 2006"}

func sourceYear(value any) int {
	text, ok := value.(string)
	if !ok {
		return 0
	}
	match := yearPrefix.FindStringSubmatch(strings.TrimSpace(text))
	if len(match) >= 2 {
		year, _ := strconv.Atoi(match[1])
		return year
	}
	match = yearAtEnd.FindStringSubmatch(strings.TrimSpace(text))
	if len(match) < 2 {
		return 0
	}
	year, _ := strconv.Atoi(match[1])
	return year
}
func sourceDatePrecision(value any) string {
	if !hasSourceValue(value) {
		return "not_recorded"
	}
	text, ok := value.(string)
	if !ok {
		return "unparsed_source_value"
	}
	value = strings.TrimSpace(text)
	if value == "" {
		return "not_recorded"
	}
	s := strings.ToLower(strings.TrimSpace(text))
	if parseSourceDay(text) {
		return "day"
	}
	if !yearPrefix.MatchString(s) {
		return "unparsed_source_value"
	}
	if strings.HasPrefix(s, "c.") || strings.HasPrefix(s, "ca") || strings.HasPrefix(s, "circa") {
		return "approximate_year"
	}
	if _, err := time.Parse("2006-01", text); err == nil {
		return "month"
	}
	if regexp.MustCompile(`^\d{4}$`).MatchString(text) {
		return "year"
	}
	return "unparsed_source_value"
}

func parseSourceDay(value string) bool {
	if _, err := time.Parse("2006-01-02", value); err == nil {
		return true
	}
	for _, layout := range namedDayLayouts {
		if _, err := time.Parse(layout, value); err == nil {
			return true
		}
	}
	return false
}
