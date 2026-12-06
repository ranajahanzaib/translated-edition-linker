"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

type Work = {
  source_id: string;
  title: string;
  first_publish_date?: string | number | null;
  authors?: { name?: string }[];
};
type Edition = {
  source_id: string;
  work_source_id: string;
  title: string;
  publication_date?: string | null;
  languages: string[];
  translator_credit_candidates: { name_as_recorded: string }[];
  translation_of?: unknown;
  translated_from?: unknown;
};
type SearchPayload = { data: Work[]; total: number };
type EditionPayload = { data: Edition[]; total: number; snapshot?: string };
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

function sourceValue(value: unknown) {
  if (typeof value === "string") return value;
  return value == null ? "" : JSON.stringify(value);
}

function hasSourceValue(value: unknown) {
  if (typeof value === "string") return value.trim().length > 0;
  if (Array.isArray(value)) return value.length > 0;
  if (value && typeof value === "object") return Object.keys(value).length > 0;
  return value != null;
}

export default function WorkComparison() {
  const [selected, setSelected] = useState<Work[]>([]);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<Work[]>([]);
  const [editions, setEditions] = useState<Record<string, Edition[]>>({});
  const [searching, setSearching] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    let live = true;
    const ids = new URLSearchParams(window.location.search)
      .getAll("work")
      .slice(0, 4);
    if (!ids.length) return;
    Promise.all(
      ids.map((id) =>
        fetch(`${api}/api/v1/works/${encodeURIComponent(id)}`).then(
          async (response) => {
            if (!response.ok) return null;
            const payload = (await response.json()) as { data: Work };
            return payload.data;
          },
        ),
      ),
    )
      .then((rows) => {
        if (live) {
          const validRows = rows.filter((row): row is Work => row !== null);
          setSelected(validRows);
          setLoading(validRows.length >= 2);
          setHydrated(true);
        }
      })
      .catch(() => {
        if (live) setHydrated(true);
      });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    if (query.trim().length < 2) return;
    const timer = window.setTimeout(() => {
      fetch(
        `${api}/api/v1/works?limit=20&q=${encodeURIComponent(query.trim())}`,
      )
        .then(async (response) => {
          if (!response.ok) throw new Error("Work search is unavailable.");
          return response.json() as Promise<SearchPayload>;
        })
        .then((result) => {
          if (live) setMatches(result.data);
        })
        .catch(() => {
          if (live) setMatches([]);
        })
        .finally(() => {
          if (live) setSearching(false);
        });
    }, 180);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  useEffect(() => {
    let live = true;
    if (selected.length < 2) return;
    Promise.all(
      selected.map(async (work) => {
        const id = work.source_id.split("/").pop();
        const response = await fetch(
          `${api}/api/v1/works/${encodeURIComponent(id ?? "")}/editions`,
        );
        if (!response.ok)
          throw new Error(`Unable to load editions for ${work.title}.`);
        const payload = (await response.json()) as EditionPayload;
        return [work.source_id, payload.data] as const;
      }),
    )
      .then((rows) => {
        if (live) {
          setEditions(Object.fromEntries(rows));
          setError("");
        }
      })
      .catch((reason) => {
        if (live)
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to load comparison records.",
          );
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [selected]);

  useEffect(() => {
    if (!hydrated) return;
    const params = new URLSearchParams();
    for (const work of selected)
      params.append("work", work.source_id.split("/").pop() ?? "");
    const queryString = params.toString();
    window.history.replaceState(
      null,
      "",
      queryString
        ? `${window.location.pathname}?${queryString}`
        : window.location.pathname,
    );
  }, [hydrated, selected]);

  const selectedIDs = useMemo(
    () => new Set(selected.map((work) => work.source_id)),
    [selected],
  );
  const sharedLanguages =
    selected.length >= 2
      ? [
          ...new Set(
            (editions[selected[0].source_id] ?? [])
              .flatMap((edition) => edition.languages ?? [])
              .filter(Boolean),
          ),
        ]
          .filter((language) =>
            selected
              .slice(1)
              .every((work) =>
                (editions[work.source_id] ?? []).some((edition) =>
                  edition.languages?.includes(language),
                ),
              ),
          )
          .sort()
      : [];
  const sharedCreditStrings =
    selected.length >= 2
      ? [
          ...new Set(
            (editions[selected[0].source_id] ?? []).flatMap((edition) =>
              (edition.translator_credit_candidates ?? [])
                .map((credit) => credit.name_as_recorded)
                .filter(Boolean),
            ),
          ),
        ]
          .filter((name) =>
            selected
              .slice(1)
              .every((work) =>
                (editions[work.source_id] ?? []).some((edition) =>
                  edition.translator_credit_candidates?.some(
                    (credit) => credit.name_as_recorded === name,
                  ),
                ),
              ),
          )
          .sort((a, b) => a.localeCompare(b))
      : [];
  function add(work: Work) {
    if (selected.length < 4 && !selectedIDs.has(work.source_id)) {
      setLoading(true);
      setError("");
      setHydrated(true);
      setSelected((rows) => [...rows, work]);
    }
    setQuery("");
    setMatches([]);
  }
  function remove(sourceID: string) {
    setLoading(selected.length > 2);
    setError("");
    setHydrated(true);
    setSelected((rows) => rows.filter((work) => work.source_id !== sourceID));
  }

  const shareURL =
    typeof window === "undefined"
      ? ""
      : (() => {
          const url = new URL(window.location.href);
          url.search = "";
          for (const work of selected)
            url.searchParams.append(
              "work",
              work.source_id.split("/").pop() ?? "",
            );
          return url.href;
        })();

  return (
    <main className="detailShell">
      <header className="detailHeader">
        <Link href="/">← Research overview</Link>
        <span>WORK COMPARISON</span>
        <Link href="/lineage">Explore relationships →</Link>
      </header>
      <div className="detailTitle">
        <div className="eyebrow">SOURCE-BACKED CATALOG COMPARISON</div>
        <h1>Compare works</h1>
        <p>
          Compare two to four work records and their associated editions. Share
          this view using its URL.
        </p>
      </div>
      <section
        className="detailSection comparisonPicker"
        aria-label="Select works to compare"
      >
        <label htmlFor="comparison-search">
          Find a work by title or Open Library ID
        </label>
        <input
          id="comparison-search"
          value={query}
          maxLength={200}
          disabled={selected.length >= 4}
          onChange={(event) => {
            const value = event.target.value;
            setQuery(value);
            if (value.trim().length < 2) {
              setMatches([]);
              setSearching(false);
            } else setSearching(true);
          }}
          placeholder={
            selected.length >= 4
              ? "Remove a work to add another"
              : "Search at least two characters…"
          }
        />
        {searching && (
          <p className="editionExplorerStatus" role="status">
            Searching source work records…
          </p>
        )}
        {matches.length > 0 && (
          <ul className="comparisonMatches">
            {matches
              .filter((work) => !selectedIDs.has(work.source_id))
              .map((work) => (
                <li key={work.source_id}>
                  <button
                    onClick={() => add(work)}
                    disabled={selected.length >= 4}
                  >
                    <span>{work.title}</span>
                    <small>
                      {work.source_id}
                      {work.first_publish_date
                        ? ` · ${work.first_publish_date}`
                        : ""}
                    </small>
                  </button>
                </li>
              ))}
          </ul>
        )}
        {!searching && query.trim().length >= 2 && matches.length === 0 && (
          <p className="editionExplorerStatus">No matching works found.</p>
        )}
        <div className="comparisonSelected">
          {selected.map((work) => (
            <span key={work.source_id}>
              {work.title}
              <small>{work.source_id}</small>
              <button
                aria-label={`Remove ${work.title}`}
                onClick={() => remove(work.source_id)}
              >
                ×
              </button>
            </span>
          ))}
        </div>
        {selected.length < 2 && (
          <p className="editionExplorerStatus">
            Select at least two works to compare. You can add up to four.
          </p>
        )}
        {selected.length >= 2 && (
          <div className="comparisonShare">
            <span>Shareable comparison URL</span>
            <code>{shareURL}</code>
            <button onClick={() => navigator.clipboard?.writeText(shareURL)}>
              Copy URL
            </button>
          </div>
        )}
      </section>
      {error && (
        <p role="alert" className="editionExplorerStatus">
          {error}
        </p>
      )}
      {loading && (
        <p role="status" className="editionExplorerStatus">
          Loading edition records…
        </p>
      )}
      {selected.length >= 2 && !loading && !error && (
        <section
          className="detailSection comparisonOverlap"
          aria-label="Shared catalog metadata"
        >
          <div>
            <b>Shared recorded language codes</b>
            <span>
              {sharedLanguages.length
                ? sharedLanguages.join(", ")
                : "None in every selected work"}
            </span>
          </div>
          <div>
            <b>Exact credit strings on every selected work</b>
            <span>
              {sharedCreditStrings.length
                ? sharedCreditStrings.join("; ")
                : "None recorded"}
            </span>
          </div>
          <p>
            Exact name-string overlap is not evidence that records refer to the
            same person. Language overlap counts edition metadata, not
            translation relationships.
          </p>
        </section>
      )}
      {selected.length >= 2 && !loading && !error && (
        <section
          className="comparisonGrid"
          aria-label="Work comparison results"
        >
          {selected.map((work) => {
            const rows = editions[work.source_id] ?? [];
            const languages = [
              ...new Set(
                rows
                  .flatMap((edition) => edition.languages ?? [])
                  .filter(Boolean),
              ),
            ].sort();
            const credits = rows.flatMap((edition) =>
              (edition.translator_credit_candidates ?? []).map((credit) => ({
                ...credit,
                edition,
              })),
            );
            const assertions = rows.flatMap((edition) => [
              ...(hasSourceValue(edition.translation_of)
                ? [
                    {
                      field: "translation_of",
                      value: sourceValue(edition.translation_of),
                      edition,
                    },
                  ]
                : []),
              ...(hasSourceValue(edition.translated_from)
                ? [
                    {
                      field: "translated_from",
                      value: sourceValue(edition.translated_from),
                      edition,
                    },
                  ]
                : []),
            ]);
            const years = rows
              .map(
                (edition) =>
                  edition.publication_date?.match(/\b(\d{4})\b/)?.[1],
              )
              .filter((year): year is string => Boolean(year))
              .map(Number);
            return (
              <article className="comparisonCard" key={work.source_id}>
                <header>
                  <div>
                    <div className="eyebrow">{work.source_id}</div>
                    <h2>{work.title}</h2>
                  </div>
                  <button
                    aria-label={`Remove ${work.title}`}
                    onClick={() => remove(work.source_id)}
                  >
                    Remove
                  </button>
                </header>
                <dl className="comparisonMetrics">
                  <div>
                    <dt>First publication field</dt>
                    <dd>{work.first_publish_date ?? "Not recorded"}</dd>
                  </div>
                  <div>
                    <dt>Associated edition records</dt>
                    <dd>{rows.length}</dd>
                  </div>
                  <div>
                    <dt>Recorded language codes</dt>
                    <dd>
                      {languages.length
                        ? languages.join(", ")
                        : "None recorded"}
                    </dd>
                  </div>
                  <div>
                    <dt>Edition date range in records</dt>
                    <dd>
                      {years.length
                        ? `${Math.min(...years)}–${Math.max(...years)}`
                        : "No year parseable"}
                    </dd>
                  </div>
                  <div>
                    <dt>Translator-credit mentions</dt>
                    <dd>{credits.length}</dd>
                  </div>
                  <div>
                    <dt>Translation-field assertions</dt>
                    <dd>{assertions.length}</dd>
                  </div>
                </dl>
                <h3>Edition records</h3>
                {rows.length ? (
                  <ul className="comparisonEditionList">
                    {rows.map((edition) => (
                      <li key={edition.source_id}>
                        <a
                          href={`https://openlibrary.org${edition.source_id}`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {edition.title || "Untitled edition"} ↗
                        </a>
                        <span>
                          {edition.publication_date || "Date not recorded"} ·{" "}
                          {(edition.languages ?? []).join(", ") ||
                            "Language not recorded"}
                        </span>
                        {edition.translator_credit_candidates?.map(
                          (credit, index) => (
                            <small key={`${credit.name_as_recorded}-${index}`}>
                              Translator-credit candidate:{" "}
                              {credit.name_as_recorded}
                            </small>
                          ),
                        )}
                        {hasSourceValue(edition.translation_of) && (
                          <small>
                            translation_of:{" "}
                            {sourceValue(edition.translation_of)} · unreviewed
                            source assertion
                          </small>
                        )}
                        {hasSourceValue(edition.translated_from) && (
                          <small>
                            translated_from:{" "}
                            {sourceValue(edition.translated_from)} · unreviewed
                            source assertion
                          </small>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="rowmuted">
                    No associated edition records are loaded for this work.
                  </p>
                )}
              </article>
            );
          })}
        </section>
      )}
      <p className="graphFootnote">
        Edition membership and translation-field assertions are source metadata,
        not confirmed translation expressions. These comparisons do not infer
        translator identities, first translated publication, or translation
        counts.
      </p>
    </main>
  );
}
