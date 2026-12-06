"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type QualityPayload = {
  snapshot: string;
  works: {
    records: number;
    records_without_title: number;
    records_without_source_id: number;
  };
  editions: {
    records: number;
    records_with_title: number;
    records_with_work_link: number;
    records_with_publication_date: number;
    records_with_language_code: number;
    records_with_translator_credit_candidate: number;
    translator_credit_candidate_mentions: number;
    records_with_translation_of_field: number;
    records_with_translated_from_field: number;
    records_without_publication_date: number;
    records_without_language_code: number;
  };
  language_edition_records: { language: string; edition_records: number }[];
  methodology: string;
};
type Dataset = {
  source: string;
  source_url: string;
  retrieved_at: string;
  status: string;
  bytes_acquired: number;
  manifest_sha256: string;
  downloaded_work_and_edition_records: number;
  record_entries_with_checksums: number;
  record_counts_by_kind: Record<string, number>;
  error_entries: number;
  unresolved_seed_queries: number;
  error_examples: { query: string; message: string }[];
  unresolved_seed_examples: { query: string; reason: string }[];
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

function Coverage({
  label,
  count,
  total,
  recordType = "edition records",
}: {
  label: string;
  count: number;
  total: number;
  recordType?: string;
}) {
  const percentage = total ? Math.round((count / total) * 100) : 0;
  return (
    <div className="qualityCoverage">
      <div>
        <span>{label}</span>
        <b>
          {count} / {total}
        </b>
      </div>
      <progress
        max={total || 1}
        value={count}
        aria-label={`${label}: ${count} of ${total} records`}
      />
      <small>
        {percentage}% of {recordType}
      </small>
    </div>
  );
}

export default function DataQuality() {
  const [payload, setPayload] = useState<QualityPayload | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetch(`${api}/api/v1/quality`, { signal: controller.signal }).then(
        async (response) => {
          if (!response.ok)
            throw new Error(
              `Snapshot quality query failed (${response.status}).`,
            );
          return response.json() as Promise<QualityPayload>;
        },
      ),
      fetch(`${api}/api/v1/datasets`, { signal: controller.signal })
        .then(async (response) => {
          if (!response.ok) return null;
          const value = (await response.json()) as { data?: Dataset[] };
          return value.data?.[0] ?? null;
        })
        .catch(() => null),
    ])
      .then(([value, manifest]) => {
        setPayload(value);
        setDataset(manifest);
        setError("");
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to load source metadata counts.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const editionCount = payload?.editions.records ?? 0;
  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>DATASET QUALITY</span>
        <Link href="/editions">Browse editions →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">NORMALIZED SOURCE-FIELD COVERAGE</div>
        <h1>Dataset quality</h1>
        <p>
          Inspect which catalog fields are present in the loaded snapshot, with
          record totals and denominators.
        </p>
      </div>
      {loading && (
        <p className="editionExplorerStatus" role="status">
          Loading snapshot field counts…
        </p>
      )}
      {error && (
        <p className="lineageError" role="alert">
          {error}. Start the local API with normalized work and edition JSONL
          files.
        </p>
      )}
      {payload && (
        <>
          <section
            className="qualitySnapshot detailSection"
            aria-label="Current snapshot"
          >
            <div>
              <span>Snapshot identifier</span>
              <b>{payload.snapshot || "Not available"}</b>
            </div>
            <div>
              <span>Work records</span>
              <b>{payload.works.records}</b>
            </div>
            <div>
              <span>Edition records</span>
              <b>{editionCount}</b>
            </div>
          </section>
          <section
            className="detailSection datasetManifest"
            aria-label="Dataset snapshot provenance"
          >
            <div className="eyebrow">INGESTION MANIFEST</div>
            <h2>{dataset?.source || "Open Library starter snapshot"}</h2>
            {dataset ? (
              <>
                <div className="qualitySnapshot datasetFacts">
                  <div>
                    <span>Ingestion status</span>
                    <b>{dataset.status.replaceAll("_", " ")}</b>
                  </div>
                  <div>
                    <span>Retrieved at</span>
                    <b>{dataset.retrieved_at || "Not recorded"}</b>
                  </div>
                  <div>
                    <span>Bytes acquired</span>
                    <b>{dataset.bytes_acquired.toLocaleString()}</b>
                  </div>
                  <div>
                    <span>Work and edition records</span>
                    <b>
                      {dataset.downloaded_work_and_edition_records.toLocaleString()}
                    </b>
                  </div>
                  <div>
                    <span>Manifest SHA-256</span>
                    <b className="datasetHash">{dataset.manifest_sha256}</b>
                  </div>
                  <div>
                    <span>Entries with checksums</span>
                    <b>
                      {dataset.record_entries_with_checksums.toLocaleString()}
                    </b>
                  </div>
                </div>
                <div className="datasetKinds">
                  <b>Manifest entries by kind</b>
                  {Object.entries(dataset.record_counts_by_kind)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([kind, count]) => (
                      <span key={kind}>
                        {kind} <strong>{count}</strong>
                      </span>
                    ))}
                </div>
                <p className="qualityCaveat">
                  {dataset.error_entries} recorded ingestion errors ·{" "}
                  {dataset.unresolved_seed_queries} unresolved seed searches.
                  The manifest records attempts and checksums; unresolved and
                  failed lookups remain visible.
                </p>
                {dataset.error_examples.length > 0 && (
                  <details>
                    <summary>Ingestion error examples</summary>
                    <ul className="manifestExamples">
                      {dataset.error_examples.map((item, index) => (
                        <li key={`${item.query}-${index}`}>
                          <b>{item.query || "Source request"}</b>
                          <span>{item.message}</span>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
                {dataset.unresolved_seed_examples.length > 0 && (
                  <details>
                    <summary>Unresolved seed searches</summary>
                    <ul className="manifestExamples">
                      {dataset.unresolved_seed_examples.map((item, index) => (
                        <li key={`${item.query}-${index}`}>
                          <b>{item.query}</b>
                          <span>{item.reason}</span>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </>
            ) : (
              <p className="qualityCaveat">
                No ingestion manifest is available. Set{" "}
                <code>DATASET_MANIFEST_JSON</code> to the manifest created by
                the starter ingester to show retrieval dates, checksums, byte
                totals, and request outcomes.
              </p>
            )}
            <p className="rowmuted">
              <a
                href={dataset?.source_url || "https://openlibrary.org/"}
                target="_blank"
                rel="noreferrer"
              >
                Open Library source ↗
              </a>
            </p>
          </section>
          <section
            className="qualityGrid"
            aria-label="Normalized field coverage"
          >
            <article className="detailSection">
              <div className="eyebrow">WORK RECORDS</div>
              <h2>Work identifiers and titles</h2>
              <Coverage
                label="Records with a title"
                count={
                  payload.works.records - payload.works.records_without_title
                }
                total={payload.works.records}
                recordType="work records"
              />
              <Coverage
                label="Records with a source identifier"
                count={
                  payload.works.records -
                  payload.works.records_without_source_id
                }
                total={payload.works.records}
                recordType="work records"
              />
            </article>
            <article className="detailSection">
              <div className="eyebrow">EDITION RECORDS</div>
              <h2>Bibliographic fields</h2>
              <Coverage
                label="Records with a title"
                count={payload.editions.records_with_title}
                total={editionCount}
              />
              <Coverage
                label="Records linked to a work"
                count={payload.editions.records_with_work_link}
                total={editionCount}
              />
              <Coverage
                label="Records with a publication date field"
                count={payload.editions.records_with_publication_date}
                total={editionCount}
              />
              <Coverage
                label="Records with a language code"
                count={payload.editions.records_with_language_code}
                total={editionCount}
              />
              <Coverage
                label="Records with an extracted credit candidate"
                count={
                  payload.editions.records_with_translator_credit_candidate
                }
                total={editionCount}
              />
              <p className="rowmuted">
                {payload.editions.translator_credit_candidate_mentions}{" "}
                extracted source-attributed mentions; these do not represent
                verified unique people.
              </p>
            </article>
            <article className="detailSection">
              <div className="eyebrow">SOURCE ASSERTIONS</div>
              <h2>Fields requiring interpretation</h2>
              <Coverage
                label="Records with translation_of"
                count={payload.editions.records_with_translation_of_field}
                total={editionCount}
              />
              <Coverage
                label="Records with translated_from"
                count={payload.editions.records_with_translated_from_field}
                total={editionCount}
              />
              <p className="qualityCaveat">
                These are source-field counts. They are not confirmed
                translation links, classification results, or estimates of
                translator attribution completeness.
              </p>
            </article>
            <article className="detailSection">
              <div className="eyebrow">LANGUAGE CODE COUNTS</div>
              <h2>Edition records by language</h2>
              <p className="rowmuted">
                An edition can contain more than one language code, so these
                totals can exceed the number of records.
              </p>
              {payload.language_edition_records.length ? (
                <ul className="qualityLanguages">
                  {payload.language_edition_records.map((row) => (
                    <li key={row.language}>
                      <span>{row.language}</span>
                      <b>{row.edition_records}</b>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rowmuted">No language codes are recorded.</p>
              )}
            </article>
          </section>
          <p className="graphFootnote">
            {payload.methodology} Rejected-record details, ISBN validation, and
            ingestion-job logs are not connected to this API view yet. See the{" "}
            <Link href="/editions">edition records</Link> and the data-source
            guide in the repository.
          </p>
        </>
      )}
    </main>
  );
}
