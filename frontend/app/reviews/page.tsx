"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

type Decision = {
  action: string;
  relationship?: string;
  reason: string;
  reviewer: string;
  created_at: string;
};
type Assessment = {
  label: string;
  confidence: number;
  confidence_category: string;
  rationale: string;
  review_status: string;
  source_languages: string[];
  target_languages: string[];
  score_method: string;
  evidence: {
    evidence_type: string;
    source: string;
    source_id: string;
    detail: string;
  }[];
  contradictory_evidence: {
    evidence_type: string;
    source: string;
    source_id: string;
    detail: string;
  }[];
};
type Candidate = {
  id: string;
  edition_id: string;
  edition_title: string;
  edition_publication_date: unknown;
  edition_languages: string[];
  edition_translator_credit_candidates: { name_as_recorded: string }[];
  translation_assessment?: Assessment;
  source_work_id: string;
  source_work_title: string;
  target_work_id: string;
  target_title: string;
  target_first_publication_date: unknown;
  target_authors: unknown[];
  source_assertion: string;
  matching_feature: string;
  evidence: { source_id: string; field: string; value: string }[];
  latest_decision?: Decision;
  history_count: number;
  expression_id?: string;
};
type ExpressionGroup = {
  id: string;
  work_id: string;
  languages: string[];
  edition_ids: string[];
  status: string;
};
type Payload = {
  data: Candidate[];
  total: number;
  exported: number;
  offset: number;
  next_offset: number | null;
  truncated: boolean;
  snapshot: string;
  methodology: string;
};
type ExpressionPayload = { data: ExpressionGroup[]; total: number };
type ReviewAction =
  | "accept"
  | "reject"
  | "reclassify"
  | "keep_separate"
  | "mark_unresolved";
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

function metadataText(value: unknown) {
  if (value === null || value === undefined || value === "")
    return "Not recorded";
  if (typeof value === "string" || typeof value === "number")
    return String(value);
  return JSON.stringify(value);
}

function sameLanguageSet(left: string[], right: string[]) {
  const a = [...new Set(left.filter(Boolean))].sort();
  const b = [...new Set(right.filter(Boolean))].sort();
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

export default function ReviewsPage() {
  const [status, setStatus] = useState<"open" | "reviewed" | "all">("open");
  const [offset, setOffset] = useState(0);
  const [payload, setPayload] = useState<Payload | null>(null);
  const [expressionGroups, setExpressionGroups] = useState<ExpressionGroup[]>(
    [],
  );
  const [token, setToken] = useState("");
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [relationships, setRelationships] = useState<Record<string, string>>(
    {},
  );
  const [expressionAssignments, setExpressionAssignments] = useState<
    Record<string, string>
  >({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [loading, setLoading] = useState(true);

  const fetchQueue = useCallback(
    async (signal?: AbortSignal, requestedOffset = offset) => {
      const params = new URLSearchParams({
        status,
        limit: "200",
        offset: String(requestedOffset),
      });
      const response = await fetch(`${api}/api/v1/reviews?${params}`, {
        signal,
      });
      if (!response.ok)
        throw new Error(`Review queue request failed (${response.status}).`);
      return response.json() as Promise<Payload>;
    },
    [status, offset],
  );

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchQueue(controller.signal),
      fetch(`${api}/api/v1/expressions`, { signal: controller.signal }).then(
        (response) => {
          if (!response.ok)
            throw new Error(
              `Expression groups request failed (${response.status}).`,
            );
          return response.json() as Promise<ExpressionPayload>;
        },
      ),
    ])
      .then(([value, groups]) => {
        setPayload(value);
        setExpressionGroups(groups.data);
        setError("");
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to load the review queue.",
        );
        setPayload(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [fetchQueue]);

  async function submitDecision(candidate: Candidate, action: ReviewAction) {
    if (!token.trim()) {
      setError("Enter the local review token before saving a decision.");
      return;
    }
    const reason = reasons[candidate.id]?.trim() ?? "";
    if (reason.length < 5) {
      setError("Add at least five characters explaining the review decision.");
      return;
    }
    const relationship = relationships[candidate.id] ?? "";
    const expressionId =
      expressionAssignments[candidate.id] ?? candidate.expression_id ?? "";
    setBusy(candidate.id);
    setError("");
    setNotice("");
    try {
      const response = await fetch(
        `${api}/api/v1/reviews/${candidate.id}/decision`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            action,
            reason,
            ...(action === "reclassify" ? { relationship } : {}),
            ...(action === "accept" && expressionId
              ? { expression_id: expressionId }
              : {}),
          }),
        },
      );
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as {
          error?: string;
        };
        throw new Error(
          body.error ?? `Decision save failed (${response.status}).`,
        );
      }
      setNotice("Decision saved to the local append-only review history.");
      setReasons((current) => ({ ...current, [candidate.id]: "" }));
      setLoading(true);
      setOffset(0);
      const [nextQueue, nextExpressions] = await Promise.all([
        fetchQueue(undefined, 0),
        fetch(`${api}/api/v1/expressions`).then((response) => {
          if (!response.ok)
            throw new Error("Expression groups could not be refreshed.");
          return response.json() as Promise<ExpressionPayload>;
        }),
      ]);
      setPayload(nextQueue);
      setExpressionGroups(nextExpressions.data);
      setError("");
    } catch (reasonError) {
      setError(
        reasonError instanceof Error
          ? reasonError.message
          : "Unable to save this review decision.",
      );
    } finally {
      setLoading(false);
      setBusy("");
    }
  }

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>LOCAL EVIDENCE REVIEW</span>
        <Link href="/lineage">Explore lineage →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">HUMAN REVIEW · SOURCE ASSERTIONS</div>
        <h1>Translation candidate review</h1>
        <p>
          Review source assertions, then assign accepted editions to an
          expression group. Grouping is explicit and requires the same work and
          exact language set; otherwise a new expression is created.
        </p>
      </div>

      <section className="detailSection" aria-label="Review controls">
        <div className="editionExplorerTools">
          <div>
            <label htmlFor="review-status">Queue</label>
            <select
              id="review-status"
              value={status}
              onChange={(event) => {
                setLoading(true);
                setOffset(0);
                setStatus(event.target.value as typeof status);
              }}
            >
              <option value="open">Open</option>
              <option value="reviewed">Reviewed</option>
              <option value="all">All candidates</option>
            </select>
          </div>
          <div>
            <label htmlFor="review-token">Local review token</label>
            <input
              id="review-token"
              type="password"
              autoComplete="off"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder="Provided by the local API operator"
            />
          </div>
        </div>
        <p className="rowmuted">
          The token stays in this page’s memory and is sent only to the
          configured API. It is not saved in browser storage.
        </p>
        {loading && <p role="status">Loading review candidates…</p>}
        {error && (
          <p role="alert" className="lineageError">
            {error}
          </p>
        )}
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        {payload && (
          <div
            className="editionExplorerStatus"
            role="status"
            aria-live="polite"
          >
            {payload.total === 0
              ? "0 candidates"
              : `${payload.total} candidates · showing ${payload.offset + 1}–${payload.offset + payload.exported}`}
            {payload.snapshot ? ` · snapshot ${payload.snapshot}` : ""}
          </div>
        )}
        <p className="rowmuted">
          {expressionGroups.length} manually reviewed expression group
          {expressionGroups.length === 1 ? "" : "s"} are available for explicit
          edition assignment.
        </p>
      </section>

      {!loading && payload?.data.length === 0 && (
        <section className="detailSection">
          <p className="inspectorEmpty">
            No candidates are available in this queue for the current snapshot.
          </p>
        </section>
      )}
      {payload?.data.map((candidate) => (
        <article
          className="detailSection"
          key={candidate.id}
          aria-labelledby={`review-title-${candidate.id}`}
        >
          <div className="cardhead">
            <div>
              <div className="eyebrow">
                SOURCE ASSERTION · {candidate.id.slice(0, 12)}
              </div>
              <h2 id={`review-title-${candidate.id}`}>
                {candidate.edition_title || "Untitled edition"}
              </h2>
            </div>
            <span>
              {candidate.latest_decision
                ? `Reviewed · ${candidate.history_count} decisions`
                : "Needs review"}
            </span>
          </div>
          <div className="editionExplorerTools">
            <div>
              <b>Edition</b>
              <p>{candidate.edition_title || "Untitled edition"}</p>
              <p>
                <code>{candidate.edition_id}</code>
              </p>
              <p>
                Language codes:{" "}
                {candidate.edition_languages?.join(", ") || "Not recorded"}
              </p>
              <p>
                Publication date:{" "}
                {metadataText(candidate.edition_publication_date)}
              </p>
              <p>
                Translator-credit mentions:{" "}
                {candidate.edition_translator_credit_candidates?.length
                  ? candidate.edition_translator_credit_candidates
                      .map((credit) => credit.name_as_recorded)
                      .join("; ")
                  : "None recorded"}
              </p>
              <a
                href={`https://openlibrary.org${candidate.edition_id}`}
                target="_blank"
                rel="noreferrer"
              >
                Open source edition ↗
              </a>
            </div>
            <div>
              <b>Asserted source work</b>
              <p>{candidate.source_assertion}</p>
              <p>{candidate.target_title}</p>
              <p>
                <code>{candidate.target_work_id}</code>
              </p>
              <p>
                First publication:{" "}
                {metadataText(candidate.target_first_publication_date)}
              </p>
              <p>
                Authors:{" "}
                {candidate.target_authors?.length
                  ? candidate.target_authors.map(metadataText).join("; ")
                  : "Not recorded"}
              </p>
              <a href={`/works/${candidate.target_work_id.split("/").pop()}`}>
                Open work record ↗
              </a>
              <br />
              <a
                href={`https://openlibrary.org${candidate.target_work_id}`}
                target="_blank"
                rel="noreferrer"
              >
                Open source work ↗
              </a>
            </div>
            <div>
              <b>Edition’s catalog work</b>
              <p>
                {candidate.source_work_title ||
                  "No catalog work title recorded"}
              </p>
              <p>
                <code>
                  {candidate.source_work_id || "No work link recorded"}
                </code>
              </p>
              {candidate.source_work_id && (
                <>
                  <a
                    href={`/works/${candidate.source_work_id.split("/").pop()}`}
                  >
                    Open associated work ↗
                  </a>
                  <br />
                  <a
                    href={`https://openlibrary.org${candidate.source_work_id}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open source work ↗
                  </a>
                </>
              )}
            </div>
          </div>
          <div className="assertion">
            <b>
              Evidence assessment:{" "}
              {candidate.translation_assessment?.label?.replaceAll("_", " ") ??
                "not available"}{" "}
              · {candidate.translation_assessment?.confidence ?? "—"}/100 (
              {candidate.translation_assessment?.confidence_category?.replaceAll(
                "_",
                " ",
              ) ?? "unscored"}
              )
            </b>
            <p>
              {candidate.translation_assessment?.rationale ??
                `Matching feature: ${candidate.matching_feature}`}
            </p>
            <p>
              Language evidence:{" "}
              {candidate.translation_assessment?.source_languages?.join(", ") ||
                "source language not recorded"}{" "}
              →{" "}
              {candidate.translation_assessment?.target_languages?.join(", ") ||
                "target language not recorded"}
            </p>
            {candidate.translation_assessment?.evidence?.map((item, index) => (
              <p key={`${item.evidence_type}-${index}`}>
                {item.evidence_type.replaceAll("_", " ")} · {item.source_id}:{" "}
                {item.detail}
              </p>
            ))}
            {candidate.translation_assessment?.contradictory_evidence?.map(
              (item, index) => (
                <p key={`contradiction-${index}`}>
                  Contradictory · {item.source_id}: {item.detail}
                </p>
              ),
            )}
            <small>
              {candidate.translation_assessment?.score_method ??
                "No assessment was recorded."}{" "}
              The score is an unvalidated heuristic, not a probability or review
              decision. Matching feature: {candidate.matching_feature}
            </small>
          </div>
          {candidate.expression_id && (
            <p className="rowmuted">
              Assigned expression: <code>{candidate.expression_id}</code>
            </p>
          )}
          {candidate.latest_decision && (
            <div className="assertion">
              <b>
                Most recent decision:{" "}
                {candidate.latest_decision.action.replaceAll("_", " ")}
              </b>
              <p>{candidate.latest_decision.reason}</p>
              <small>
                {new Date(
                  candidate.latest_decision.created_at,
                ).toLocaleString()}
              </small>
            </div>
          )}
          <form
            onSubmit={(event) => event.preventDefault()}
            className="reviewDecisionForm"
          >
            <label htmlFor={`reason-${candidate.id}`}>Review rationale</label>
            <textarea
              id={`reason-${candidate.id}`}
              minLength={5}
              maxLength={2000}
              required
              value={reasons[candidate.id] ?? ""}
              onChange={(event) =>
                setReasons((current) => ({
                  ...current,
                  [candidate.id]: event.target.value,
                }))
              }
              placeholder="Describe the source evidence checked and why it supports this decision."
            />
            <label htmlFor={`expression-${candidate.id}`}>
              Expression assignment for an accepted translation
            </label>
            <select
              id={`expression-${candidate.id}`}
              value={
                expressionAssignments[candidate.id] ??
                candidate.expression_id ??
                ""
              }
              onChange={(event) =>
                setExpressionAssignments((current) => ({
                  ...current,
                  [candidate.id]: event.target.value,
                }))
              }
            >
              <option value="">Create a new expression</option>
              {expressionGroups
                .filter(
                  (group) =>
                    group.work_id === candidate.target_work_id &&
                    sameLanguageSet(
                      group.languages,
                      candidate.edition_languages,
                    ),
                )
                .map((group) => (
                  <option value={group.id} key={group.id}>
                    {group.languages.join(", ")} · {group.edition_ids.length}{" "}
                    edition{group.edition_ids.length === 1 ? "" : "s"} ·{" "}
                    {group.id.slice(0, 8)}
                  </option>
                ))}
            </select>
            <div className="editionExplorerTools">
              <button
                type="button"
                disabled={busy === candidate.id}
                onClick={() => void submitDecision(candidate, "accept")}
              >
                {(expressionAssignments[candidate.id] ??
                candidate.expression_id)
                  ? "Accept into expression"
                  : "Accept as new expression"}
              </button>
              <button
                type="button"
                disabled={busy === candidate.id}
                onClick={() => void submitDecision(candidate, "reject")}
              >
                Reject assertion
              </button>
              <button
                type="button"
                disabled={busy === candidate.id}
                onClick={() => void submitDecision(candidate, "keep_separate")}
              >
                Keep separate
              </button>
              <button
                type="button"
                disabled={busy === candidate.id}
                onClick={() =>
                  void submitDecision(candidate, "mark_unresolved")
                }
              >
                Mark unresolved
              </button>
              <div>
                <label htmlFor={`relationship-${candidate.id}`}>
                  Reclassify as
                </label>
                <select
                  id={`relationship-${candidate.id}`}
                  value={relationships[candidate.id] ?? "revision"}
                  onChange={(event) =>
                    setRelationships((current) => ({
                      ...current,
                      [candidate.id]: event.target.value,
                    }))
                  }
                >
                  <option value="ordinary_edition">Ordinary edition</option>
                  <option value="reprint">Reprint</option>
                  <option value="revision">Revision</option>
                  <option value="abridgement">Abridgement</option>
                  <option value="adaptation">Adaptation</option>
                  <option value="bilingual">Bilingual edition</option>
                  <option value="compilation">Compilation</option>
                </select>
                <button
                  type="button"
                  disabled={busy === candidate.id}
                  onClick={() => void submitDecision(candidate, "reclassify")}
                >
                  Save reclassification
                </button>
              </div>
            </div>
          </form>
        </article>
      ))}
      {payload && payload.total > 200 && (
        <div className="editionExplorerPagination">
          <button
            disabled={loading || offset === 0}
            onClick={() => {
              setLoading(true);
              setOffset(Math.max(0, offset - 200));
            }}
          >
            Previous candidates
          </button>
          <span>
            Page {Math.floor(offset / 200) + 1} of{" "}
            {Math.ceil(payload.total / 200)}
          </span>
          <button
            disabled={loading || payload.next_offset === null}
            onClick={() => {
              setLoading(true);
              setOffset(payload.next_offset ?? offset);
            }}
          >
            Next candidates
          </button>
        </div>
      )}
      {payload && (
        <p className="graphFootnote">
          {payload.methodology} Decisions are append-only; a later decision
          supersedes the displayed state without deleting earlier history.
        </p>
      )}
    </main>
  );
}
