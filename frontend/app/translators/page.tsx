"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type SourceEdition = {
  edition_id: string;
  edition_title: string;
  work_id: string;
  method: string;
};
type CreditCandidate = {
  name_as_recorded: string;
  candidate_credits: number;
  identity_status: string;
  source_editions: SourceEdition[];
};
type Payload = {
  data: CreditCandidate[];
  total: number;
  note: string;
  snapshot: string;
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function TranslatorCreditsPage() {
  const [query, setQuery] = useState("");
  const [payload, setPayload] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ q: query });
    fetch(`${api}/api/v1/translators?${params}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error(`Credit search failed (${response.status}).`);
        return response.json() as Promise<Payload>;
      })
      .then((value) => {
        setPayload(value);
        setError("");
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setPayload(null);
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to load source credit records.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [query]);

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>TRANSLATOR CREDIT RECORDS</span>
        <Link href="/editions">Browse editions →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">SOURCE-ATTRIBUTED NAME STRINGS</div>
        <h1>Translator credit candidates</h1>
        <p>
          Explore catalog mentions with source records. Names are not resolved
          to person identities.
        </p>
      </div>
      <section
        className="detailSection"
        aria-label="Translator credit candidate search and results"
      >
        <label className="creditSearch" htmlFor="credit-search">
          Search recorded name
        </label>
        <input
          id="credit-search"
          value={query}
          maxLength={200}
          onChange={(event) => {
            setLoading(true);
            setQuery(event.target.value);
          }}
          placeholder="Search a name…"
        />
        <div className="editionExplorerStatus" role="status" aria-live="polite">
          {loading
            ? "Loading source credit records…"
            : error
              ? error
              : `${payload?.total ?? 0} recorded name candidates · ${payload?.snapshot ?? "no snapshot"}`}
        </div>
        <p className="dataExportRow">
          <a
            className="dataExportLink"
            href={`${api}/api/v1/exports/attribution?${new URLSearchParams({ format: "csv", q: query, limit: "5000" })}`}
          >
            Download filtered attribution CSV
          </a>
          <span>Up to 5,000 source credit rows</span>
        </p>
        {error ? (
          <p className="rowmuted" role="alert">
            The API is unavailable. Start it after normalizing the starter
            corpus.
          </p>
        ) : (
          <>
            <p className="graphFootnote">
              {payload?.note ??
                "Each row groups identical name strings only. This does not confirm identity or translator role."}
            </p>
            <div className="tableScroll creditResults">
              <table>
                <caption className="srOnly">
                  Source-attributed translator credit name candidates
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Name as recorded</th>
                    <th scope="col">Credit mentions</th>
                    <th scope="col">Identity status</th>
                    <th scope="col">Source edition records</th>
                  </tr>
                </thead>
                <tbody>
                  {payload?.data.map((candidate) => (
                    <tr key={candidate.name_as_recorded}>
                      <td>
                        <b>{candidate.name_as_recorded}</b>
                      </td>
                      <td>{candidate.candidate_credits}</td>
                      <td>{candidate.identity_status.replaceAll("_", " ")}</td>
                      <td>
                        <ul className="creditEditionList">
                          {candidate.source_editions.map((item) => (
                            <li key={item.edition_id}>
                              <a
                                href={`https://openlibrary.org${item.edition_id}`}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {item.edition_title || item.edition_id} ↗
                              </a>
                              {item.work_id && (
                                <>
                                  {" "}
                                  ·{" "}
                                  <Link
                                    href={`/works/${item.work_id.split("/").pop()}`}
                                  >
                                    {item.work_id}
                                  </Link>
                                </>
                              )}
                              <small>{item.method.replaceAll("_", " ")}</small>
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!loading && !payload?.data.length && (
                <p className="inspectorEmpty">
                  No source-attributed names match this search.
                </p>
              )}
            </div>
          </>
        )}
      </section>
      <p className="graphFootnote">
        A missing catalog mention does not establish that a publication lacked
        translator attribution.
      </p>
    </main>
  );
}
