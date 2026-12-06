"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Work = {
  source_id: string;
  title: string;
  source: string;
  first_publish_date?: string | null;
  authors?: unknown[];
};
type Credit = {
  name_as_recorded: string;
  role_as_recorded?: string;
  extraction_method: string;
  confidence_category: string;
};
type Edition = {
  source_id: string;
  title: string;
  publication_date?: string | null;
  languages: string[];
  work_source_id: string;
  translator_credit_candidates: Credit[];
  translation_of?: unknown;
  translated_from?: unknown;
};
type Candidate = {
  id: string;
  edition_id: string;
  edition_title: string;
  edition_languages: string[];
  target_title: string;
  source_assertion: string;
  latest_decision?: { action: string; reason: string; reviewer: string };
  evidence: Record<string, unknown>[];
};
type Result<T> = { data: T; total?: number; note?: string };
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function WorkDetail({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const [id, setId] = useState("");
  const [work, setWork] = useState<Work | null>(null);
  const [editions, setEditions] = useState<Edition[]>([]);
  const [translations, setTranslations] = useState<Result<Candidate[]> | null>(
    null,
  );
  const [evidence, setEvidence] = useState<Result<unknown[]> | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    params.then(({ id: value }) => {
      if (!live) return;
      setId(value);
      const workPath = `${api}/api/v1/works/${encodeURIComponent(value)}`;
      Promise.all([
        fetch(workPath).then(async (response) => {
          if (!response.ok)
            throw new Error(`Work request failed (${response.status}).`);
          return response.json();
        }),
        fetch(`${workPath}/editions`).then(async (response) => {
          if (!response.ok)
            throw new Error(`Edition request failed (${response.status}).`);
          return response.json();
        }),
        fetch(`${workPath}/translations`).then(async (response) => {
          if (!response.ok)
            throw new Error(
              `Translation candidate request failed (${response.status}).`,
            );
          return response.json();
        }),
        fetch(`${workPath}/evidence`).then(async (response) => {
          if (!response.ok)
            throw new Error(`Evidence request failed (${response.status}).`);
          return response.json();
        }),
      ])
        .then(
          ([workResult, editionResult, translationResult, evidenceResult]) => {
            if (!live) return;
            setWork(workResult.data);
            setEditions((editionResult as Result<Edition[]>).data);
            setTranslations(translationResult as Result<Candidate[]>);
            setEvidence(evidenceResult as Result<unknown[]>);
          },
        )
        .catch((reason) => {
          if (live)
            setError(
              reason instanceof Error
                ? reason.message
                : "Unable to load this work.",
            );
        });
    });
    return () => {
      live = false;
    };
  }, [params]);

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>WORK RECORD / {id}</span>
        {work && (
          <Link href={`/lineage?work_id=${encodeURIComponent(work.source_id)}`}>
            Explore lineage →
          </Link>
        )}
      </header>
      {error ? (
        <div className="notice">
          <b>Work unavailable</b>
          <p>{error}</p>
        </div>
      ) : !work ? (
        <p className="rowmuted">Loading source record…</p>
      ) : (
        <>
          <div className="detailTitle">
            <div className="eyebrow">OPEN LIBRARY WORK · {work.source_id}</div>
            <h1>{work.title}</h1>
            <p>
              {work.first_publish_date ||
                "First publication date not recorded in this source record"}
            </p>
          </div>
          <section className="detailSection">
            <div className="cardhead">
              <div>
                <label>TRANSLATION CANDIDATES</label>
                <h2>{translations?.total ?? 0} source assertions</h2>
              </div>
              <Link href="/reviews">Open review queue →</Link>
            </div>
            <p className="rowmuted">{translations?.note}</p>
            {translations?.data.length ? (
              translations.data.map((candidate) => (
                <article className="editionCard" key={candidate.id}>
                  <div className="editionTop">
                    <h3>{candidate.edition_title || candidate.edition_id}</h3>
                    <span>
                      {candidate.latest_decision
                        ? candidate.latest_decision.action.replaceAll("_", " ")
                        : "Needs review"}
                    </span>
                  </div>
                  <p className="sourceId">
                    Edition {candidate.edition_id} · languages:{" "}
                    {candidate.edition_languages.length
                      ? candidate.edition_languages.join(", ")
                      : "not recorded"}
                  </p>
                  <div className="assertion">
                    <b>translation_of source assertion</b>
                    <p>{candidate.source_assertion}</p>
                    <small>Target work: {candidate.target_title}</small>
                  </div>
                  {candidate.latest_decision && (
                    <div className="assertion">
                      <b>
                        Latest reviewer rationale ·{" "}
                        {candidate.latest_decision.reviewer}
                      </b>
                      <p>{candidate.latest_decision.reason}</p>
                    </div>
                  )}
                  <details>
                    <summary>Source evidence</summary>
                    <pre className="evidenceBlock">
                      {JSON.stringify(candidate.evidence, null, 2)}
                    </pre>
                  </details>
                </article>
              ))
            ) : (
              <p className="rowmuted">
                No unique exact-title translation candidates point to this work
                in the current snapshot.
              </p>
            )}
          </section>
          <section className="detailSection">
            <div className="cardhead">
              <div>
                <label>ASSOCIATED EDITIONS</label>
                <h2>{editions.length} source records</h2>
              </div>
            </div>
            {editions.length ? (
              editions.map((edition) => (
                <article className="editionCard" key={edition.source_id}>
                  <div className="editionTop">
                    <h3>{edition.title || "Untitled edition"}</h3>
                    <span>
                      {edition.publication_date ||
                        "Publication date not recorded"}
                    </span>
                  </div>
                  <p className="sourceId">
                    {edition.source_id} · languages:{" "}
                    {edition.languages.length
                      ? edition.languages.join(", ")
                      : "not recorded"}
                  </p>
                  {edition.translator_credit_candidates?.length > 0 && (
                    <div className="credits">
                      <b>Translator credit candidates</b>
                      {edition.translator_credit_candidates.map(
                        (credit, index) => (
                          <p key={`${credit.name_as_recorded}-${index}`}>
                            {credit.name_as_recorded}{" "}
                            <small>
                              · {credit.extraction_method} ·{" "}
                              {credit.confidence_category}
                            </small>
                          </p>
                        ),
                      )}
                    </div>
                  )}
                  {Boolean(edition.translation_of) && (
                    <div className="assertion">
                      <b>Source translation field · needs review</b>
                      <p>
                        {typeof edition.translation_of === "string"
                          ? edition.translation_of
                          : JSON.stringify(edition.translation_of)}
                      </p>
                    </div>
                  )}
                </article>
              ))
            ) : (
              <p className="rowmuted">
                No edition records are available for this work in the current
                snapshot.
              </p>
            )}
          </section>
          <section className="detailSection">
            <label>RELATIONSHIP EVIDENCE</label>
            <h2>Assertions for review</h2>
            <p className="rowmuted">
              Fields shown here preserve source claims. They do not confirm
              translation links.
            </p>
            <div className="evidenceSummary">
              {evidence?.total ?? 0} source assertions · snapshot-backed
            </div>
          </section>
        </>
      )}
    </main>
  );
}
