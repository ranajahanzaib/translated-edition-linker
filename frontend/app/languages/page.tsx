"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type FlowEvidence = {
  edition_id: string;
  edition_title: string;
  source_language_values: string[];
  target_language_values: string[];
};
type Flow = {
  source_language: string;
  target_language: string;
  candidate_edition_records: number;
  evidence: FlowEvidence[];
};
type Payload = {
  data: Flow[];
  snapshot: string;
  methodology_version: string;
  measure: string;
  interpretation: string;
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function LanguageFlowsPage() {
  const [payload, setPayload] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${api}/api/v1/languages/flows`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error(`Language flow request failed (${response.status}).`);
        return response.json() as Promise<Payload>;
      })
      .then((value) => {
        setPayload(value);
        setError("");
      })
      .catch((reason) => {
        if (!controller.signal.aborted) {
          setPayload(null);
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to load source language assertions.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>LANGUAGE PAIR CANDIDATES</span>
        <Link href="/lineage">Explore lineage →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">SOURCE-DECLARED PAIRS</div>
        <h1>Language flows</h1>
        <p>
          Inspect edition records that name a source language and a publication
          language on the same record.
        </p>
      </div>
      <section
        className="detailSection"
        aria-label="Source-declared language-pair candidates"
      >
        <p className="editionExplorerStatus" role="status" aria-live="polite">
          {loading
            ? "Loading source language pairs…"
            : error ||
              `${payload?.data.length ?? 0} language pairs · snapshot ${payload?.snapshot || "unavailable"}`}
        </p>
        <p className="dataExportRow">
          <a
            className="dataExportLink"
            href={`${api}/api/v1/exports/language-flows?${new URLSearchParams({ format: "csv", limit: "5000" })}`}
          >
            Download language-pair CSV
          </a>
          <span>Snapshot-scoped statistics with edition evidence</span>
        </p>
        {error ? (
          <p className="rowmuted" role="alert">
            The API is unavailable. Start it after normalizing the starter
            corpus.
          </p>
        ) : loading ? null : payload?.data.length ? (
          <div className="tableScroll">
            <table>
              <caption className="srOnly">
                Source-declared language-pair candidate records
              </caption>
              <thead>
                <tr>
                  <th scope="col">Source language</th>
                  <th scope="col">Publication language</th>
                  <th scope="col">Edition records</th>
                  <th scope="col">Source evidence</th>
                </tr>
              </thead>
              <tbody>
                {payload.data.map((flow) => (
                  <tr key={`${flow.source_language}-${flow.target_language}`}>
                    <td>
                      <strong lang={flow.source_language}>
                        {flow.source_language.toUpperCase()}
                      </strong>
                    </td>
                    <td>
                      <strong lang={flow.target_language}>
                        {flow.target_language.toUpperCase()}
                      </strong>
                    </td>
                    <td>{flow.candidate_edition_records}</td>
                    <td>
                      <ul className="languageEvidenceList">
                        {flow.evidence.map((item) => (
                          <li key={item.edition_id}>
                            <a
                              href={`https://openlibrary.org${item.edition_id}`}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {item.edition_title || item.edition_id} ↗
                            </a>
                            <small>{item.edition_id}</small>
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="inspectorEmpty">
            No edition records declare both a source language and a publication
            language in this snapshot.
          </p>
        )}
        {payload && (
          <div className="languageFlowNotes">
            <p>
              <b>What the count measures</b>
              {payload.measure}.
            </p>
            <p>
              <b>How to interpret it</b>
              {payload.interpretation}
            </p>
            <p>
              <b>Methodology</b>
              {payload.methodology_version}
            </p>
          </div>
        )}
      </section>
    </main>
  );
}
