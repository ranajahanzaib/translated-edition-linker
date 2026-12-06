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
  translation_of?: unknown;
};
type Payload = {
  data: Edition[];
  total: number;
  nextOffset: number | null;
  snapshot: string;
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function EditionExplorer() {
  const [query, setQuery] = useState("");
  const [pageSize, setPageSize] = useState(20);
  const [offset, setOffset] = useState(0);
  const [payload, setPayload] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [exportError, setExportError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      q: query,
      limit: String(pageSize),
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
            : "Unable to load edition records.",
        );
        setPayload(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [query, pageSize, offset]);

  async function exportDataset(format: "csv" | "json") {
    const params = new URLSearchParams({ format, q: query, limit: "5000" });
    try {
      const response = await fetch(`${api}/api/v1/exports/editions?${params}`);
      if (!response.ok)
        throw new Error(`Edition export failed (${response.status}).`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `literary-lineage-editions.${format}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setExportError("");
    } catch (reason) {
      setExportError(
        reason instanceof Error
          ? reason.message
          : "Unable to export edition records.",
      );
    }
  }

  const pageCount = Math.max(1, Math.ceil((payload?.total ?? 0) / pageSize));
  const currentPage = Math.floor(offset / pageSize) + 1;

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>EDITION EXPLORER</span>
        <Link href="/lineage">Explore relationships →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">SOURCE-LINKED BIBLIOGRAPHIC RECORDS</div>
        <h1>Edition explorer</h1>
        <p>
          Search the edition records in the current snapshot. Catalog membership
          does not confirm translation lineage.
        </p>
      </div>
      <section
        className="detailSection editionExplorer"
        aria-label="Edition search and results"
      >
        <div className="editionExplorerTools">
          <div className="editionSearch">
            <label htmlFor="edition-search">
              Search title or Open Library ID
            </label>
            <input
              id="edition-search"
              value={query}
              maxLength={200}
              onChange={(event) => {
                setLoading(true);
                setQuery(event.target.value);
                setOffset(0);
              }}
              placeholder="Search edition records…"
            />
          </div>
          <div className="editionPageSize">
            <label htmlFor="edition-page-size">Rows per page</label>
            <select
              id="edition-page-size"
              value={pageSize}
              onChange={(event) => {
                setLoading(true);
                setPageSize(Number(event.target.value));
                setOffset(0);
              }}
            >
              <option value={20}>20</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </div>
          <button
            onClick={() => exportDataset("csv")}
            disabled={!payload?.data.length}
          >
            Export filtered CSV
          </button>
          <button
            onClick={() => exportDataset("json")}
            disabled={!payload?.data.length}
          >
            Export filtered JSON
          </button>
        </div>
        {exportError && (
          <p className="rowmuted" role="alert">
            {exportError}
          </p>
        )}
        <div className="editionExplorerStatus" role="status" aria-live="polite">
          {loading
            ? "Loading source edition records…"
            : error
              ? error
              : `${payload?.total ?? 0} records · page ${currentPage} of ${pageCount}${payload?.snapshot ? ` · snapshot ${payload.snapshot}` : ""}`}
        </div>
        {error ? (
          <p className="rowmuted" role="alert">
            The API is unavailable. Start it after normalizing the starter
            corpus.
          </p>
        ) : (
          <div className="tableScroll">
            <table>
              <caption className="srOnly">
                Edition records from the current source snapshot
              </caption>
              <thead>
                <tr>
                  <th scope="col">Edition</th>
                  <th scope="col">Work</th>
                  <th scope="col">Languages</th>
                  <th scope="col">Publication date</th>
                  <th scope="col">Translator credit candidates</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {payload?.data.map((edition) => (
                  <tr key={edition.source_id}>
                    <td>
                      <b>{edition.title || "Untitled edition"}</b>
                      <br />
                      <code>{edition.source_id}</code>
                    </td>
                    <td>
                      {edition.work_source_id ? (
                        <Link
                          href={`/works/${edition.work_source_id.split("/").pop()}`}
                        >
                          {edition.work_source_id}
                        </Link>
                      ) : (
                        "Not linked"
                      )}
                    </td>
                    <td>
                      {edition.languages.length
                        ? edition.languages.join(", ")
                        : "Not recorded"}
                    </td>
                    <td>{edition.publication_date || "Not recorded"}</td>
                    <td>
                      {(edition.translator_credit_candidates ?? []).length
                        ? edition.translator_credit_candidates
                            .map((item) => item.name_as_recorded)
                            .join("; ")
                        : "No candidate recorded"}
                    </td>
                    <td>
                      <a
                        className="nowrapLink"
                        href={`https://openlibrary.org${edition.source_id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open Library ↗
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!loading && !error && !payload?.data.length && (
              <p className="inspectorEmpty">
                No edition records match this search.
              </p>
            )}
          </div>
        )}
        <div className="editionExplorerPagination">
          <button
            onClick={() => {
              setLoading(true);
              setOffset(Math.max(0, offset - pageSize));
            }}
            disabled={loading || offset === 0}
          >
            Previous page
          </button>
          <button
            onClick={() => {
              setLoading(true);
              setOffset(offset + pageSize);
            }}
            disabled={loading || !payload?.nextOffset}
          >
            Next page
          </button>
        </div>
      </section>
      <p className="graphFootnote">
        Translator mentions remain unresolved source-attributed candidates.
        Dates preserve the source’s recorded precision.
      </p>
    </main>
  );
}
