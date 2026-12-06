"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Edition = {
  source_id: string;
  work_source_id: string;
  title: string;
  publication_date?: string | null;
  languages: string[];
  translator_credit_candidates: { name_as_recorded: string }[];
};
type Payload = {
  data: Edition[];
  total: number;
  nextOffset: number | null;
  snapshot: string;
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

function dateEvidence(value?: string | null) {
  const date = value?.trim() ?? "";
  if (!date)
    return {
      year: null,
      month: null,
      day: null,
      precision: "Date not recorded",
    };
  const exactDay = date.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (exactDay)
    return {
      year: Number(exactDay[1]),
      month: Number(exactDay[2]),
      day: Number(exactDay[3]),
      precision: "Day recorded",
    };
  const month = date.match(/^(\d{4})-(\d{2})$/);
  if (month)
    return {
      year: Number(month[1]),
      month: Number(month[2]),
      day: null,
      precision: "Month recorded",
    };
  const year = date.match(/^(\d{4})$/);
  if (year)
    return {
      year: Number(year[1]),
      month: null,
      day: null,
      precision: "Year only",
    };
  const writtenDate = date.match(
    /^(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2}),?\s+(\d{4})$/i,
  );
  if (writtenDate) {
    const monthIndex = [
      "jan",
      "feb",
      "mar",
      "apr",
      "may",
      "jun",
      "jul",
      "aug",
      "sep",
      "oct",
      "nov",
      "dec",
    ].indexOf(writtenDate[1].slice(0, 3).toLowerCase());
    return {
      year: Number(writtenDate[3]),
      month: monthIndex + 1,
      day: Number(writtenDate[2]),
      precision: "Day recorded",
    };
  }
  const approximate = date.match(/(?:c\.?|ca\.?|circa)\s*(\d{4})/i);
  if (approximate)
    return {
      year: Number(approximate[1]),
      month: null,
      day: null,
      precision: "Approximate source date",
    };
  return {
    year: null,
    month: null,
    day: null,
    precision: "Unparsed source date",
  };
}

export default function PublicationTimeline() {
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [payload, setPayload] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      q: query,
      limit: "100",
      offset: String(offset),
    });
    fetch(`${api}/api/v1/editions?${params}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error(`Edition search failed (${response.status}).`);
        return response.json() as Promise<Payload>;
      })
      .then((value) => {
        setPayload(value);
        setError("");
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to load publication records.",
        );
        setPayload(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [query, offset]);

  const events = [...(payload?.data ?? [])].sort((a, b) => {
    const da = dateEvidence(a.publication_date);
    const db = dateEvidence(b.publication_date);
    return (
      (da.year ?? Number.MAX_SAFE_INTEGER) -
        (db.year ?? Number.MAX_SAFE_INTEGER) ||
      (da.month ?? -1) - (db.month ?? -1) ||
      (da.day ?? -1) - (db.day ?? -1) ||
      (a.publication_date ?? "").localeCompare(b.publication_date ?? "") ||
      a.source_id.localeCompare(b.source_id)
    );
  });
  const currentPage = Math.floor(offset / 100) + 1;
  const pageCount = Math.max(1, Math.ceil((payload?.total ?? 0) / 100));

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>PUBLICATION TIMELINE</span>
        <Link href="/editions">Browse editions →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">SOURCE-RECORDED PUBLICATION DATES</div>
        <h1>Publication timeline</h1>
        <p>
          Explore dated edition records in the current snapshot. These events
          describe catalog publications, not verified translation milestones.
        </p>
      </div>
      <section
        className="detailSection timelineExplorer"
        aria-label="Publication timeline records"
      >
        <label className="timelineSearch" htmlFor="timeline-search">
          Search edition title or source ID
        </label>
        <input
          id="timeline-search"
          value={query}
          maxLength={200}
          onChange={(event) => {
            setLoading(true);
            setQuery(event.target.value);
            setOffset(0);
          }}
          placeholder="Search edition records…"
        />
        <p className="editionExplorerStatus" role="status" aria-live="polite">
          {loading
            ? "Loading publication records…"
            : error ||
              `${payload?.total ?? 0} edition records · page ${currentPage} of ${pageCount}${payload?.snapshot ? ` · snapshot ${payload.snapshot}` : ""}`}
        </p>
        <p className="dataExportRow">
          <a
            className="dataExportLink"
            href={`${api}/api/v1/exports/timeline?${new URLSearchParams({ format: "csv", q: query, limit: "5000" })}`}
          >
            Download filtered timeline CSV
          </a>
          <span>Up to 5,000 source records</span>
        </p>
        {error ? (
          <p className="rowmuted" role="alert">
            The API is unavailable. Start it after normalizing the starter
            corpus.
          </p>
        ) : events.length ? (
          <ol className="timelineEvents">
            {events.map((edition) => {
              const evidence = dateEvidence(edition.publication_date);
              return (
                <li key={edition.source_id}>
                  <div className="timelineDate">
                    <strong>
                      {edition.publication_date || "Date unknown"}
                    </strong>
                    <span>{evidence.precision}</span>
                  </div>
                  <div className="timelineMarker" aria-hidden="true" />
                  <article className="timelineCard">
                    <h2>{edition.title || "Untitled edition"}</h2>
                    <p>
                      {edition.languages.length
                        ? edition.languages.join(", ")
                        : "Language not recorded"}
                      {edition.translator_credit_candidates.length
                        ? ` · ${edition.translator_credit_candidates.map((item) => item.name_as_recorded).join("; ")}`
                        : ""}
                    </p>
                    <div>
                      {edition.work_source_id ? (
                        <Link
                          href={`/works/${edition.work_source_id.split("/").pop()}`}
                        >
                          {edition.work_source_id}
                        </Link>
                      ) : (
                        <span>Work not linked</span>
                      )}
                      <a
                        href={`https://openlibrary.org${edition.source_id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Source record ↗
                      </a>
                    </div>
                  </article>
                </li>
              );
            })}
          </ol>
        ) : (
          !loading && (
            <p className="inspectorEmpty">
              No edition records match this search.
            </p>
          )
        )}
        <div className="editionExplorerPagination">
          <button
            onClick={() => {
              setLoading(true);
              setOffset(Math.max(0, offset - 100));
            }}
            disabled={loading || offset === 0}
          >
            Previous page
          </button>
          <button
            onClick={() => {
              setLoading(true);
              setOffset(offset + 100);
            }}
            disabled={loading || !payload?.nextOffset}
          >
            Next page
          </button>
        </div>
      </section>
      <p className="graphFootnote">
        Dates are shown at the precision recorded by the source. A year-only
        value is not converted into a day. Translator credits are
        source-attributed candidates and do not establish a translation
        relationship.
      </p>
    </main>
  );
}
