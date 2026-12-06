package main

import (
	"encoding/csv"
	"net/http"
	"strconv"
	"strings"

	"github.com/go-chi/chi/v5"
)

func registerLanguageFlowExportRoute(r chi.Router, api API) {
	r.Get("/exports/language-flows", func(w http.ResponseWriter, req *http.Request) {
		format, limit, ok := exportOptions(w, req)
		if !ok {
			return
		}
		term := strings.ToLower(strings.TrimSpace(req.URL.Query().Get("q")))
		if len(term) > 20 {
			write(w, 400, map[string]any{"error": "query must be 20 characters or fewer"})
			return
		}
		all := languageFlows(api)
		rows := make([]languageFlow, 0, len(all.Data))
		for _, row := range all.Data {
			if term == "" || strings.Contains(row.SourceLanguage, term) || strings.Contains(row.TargetLanguage, term) {
				rows = append(rows, row)
			}
		}
		total := len(rows)
		if len(rows) > limit {
			rows = rows[:limit]
		}
		meta := map[string]any{"total": total, "exported": len(rows), "truncated": total > len(rows), "filters": map[string]string{"q": term}, "snapshot": api.snapshot, "methodology_version": all.MethodologyVersion, "measure": all.Measure, "interpretation": all.Interpretation}
		if format == "json" {
			meta["data"] = rows
			write(w, 200, meta)
			return
		}
		beginCSV(w, "language-pair-statistics.csv", api.snapshot, total, len(rows), total > len(rows), all.MethodologyVersion)
		cw := csv.NewWriter(w)
		_ = cw.Write([]string{"source_language", "target_language", "candidate_edition_records", "edition_ids", "evidence", "snapshot"})
		for _, row := range rows {
			ids := make([]string, 0, len(row.Evidence))
			for _, evidence := range row.Evidence {
				ids = append(ids, evidence.EditionID)
			}
			_ = cw.Write([]string{row.SourceLanguage, row.TargetLanguage, strconv.Itoa(row.CandidateEditions), csvSafe(jsonCell(ids)), csvSafe(jsonCell(row.Evidence)), csvSafe(api.snapshot)})
		}
		finishCSV(w, cw, "language flow export")
	})
}
