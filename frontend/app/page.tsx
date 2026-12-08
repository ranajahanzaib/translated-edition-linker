"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
type Work = {
  source_id: string;
  title: string;
  source: string;
  first_publish_date?: string | null;
};
type Payload = { data: Work[]; total: number; snapshot: string | null };
type Edition = {
  source_id: string;
  title: string;
  languages: string[];
  publication_date?: string | null;
  work_source_id: string;
};
type EditionPayload = { data: Edition[]; total: number };
type LanguageRow = { language: string; edition_records: number };
type LanguagePayload = { data: LanguageRow[]; measure: string };
type Translator = {
  name_as_recorded: string;
  candidate_credits: number;
  identity_status: string;
  source_editions: {
    edition_id: string;
    edition_title: string;
    work_id: string;
    method: string;
  }[];
};
type TranslatorPayload = { data: Translator[] };
type OverviewPayload = {
  data: {
    translation_field_candidates: number;
    confirmed_translation_links: number;
  };
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";
const nav = [
  { name: "Overview", href: "#overview", icon: "◫" },
  { name: "Work explorer", href: "/works", icon: "▤" },
  { name: "Lineage explorer", href: "/lineage", icon: "⌘" },
  { name: "Language flows", href: "/languages", icon: "⇄" },
  { name: "Review candidates", href: "/reviews", icon: "✓" },
  { name: "Publication timeline", href: "/timeline", icon: "◷" },
  { name: "Compare works", href: "/compare", icon: "⇆" },
  { name: "Attribution gaps", href: "/attribution", icon: "△" },
  { name: "Relationship confidence", href: "/confidence", icon: "◈" },
  { name: "Dataset quality", href: "/quality", icon: "◉" },
  { name: "Datasets", href: "/datasets", icon: "⛁" },
  { name: "Methodology", href: "/methodology", icon: "§" },
  { name: "Settings", href: "/settings", icon: "⚙" },
  { name: "Edition explorer", href: "/editions", icon: "▤" },
  { name: "Translator credits", href: "/translators", icon: "✦" },
];
export default function Home() {
  const [q, setQ] = useState("");
  const [data, setData] = useState<Payload | null>(null);
  const [editions, setEditions] = useState<EditionPayload | null>(null);
  const [languageRows, setLanguageRows] = useState<LanguageRow[]>([]);
  const [translators, setTranslators] = useState<Translator[]>([]);
  const [overview, setOverview] = useState<OverviewPayload | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  useEffect(() => {
    let live = true;
    Promise.all([
      fetch(`${api}/api/v1/works?limit=20&q=${encodeURIComponent(q)}`).then(
        (r) => {
          if (!r.ok) throw Error();
          return r.json();
        },
      ),
      fetch(`${api}/api/v1/editions?limit=20&q=${encodeURIComponent(q)}`).then(
        (r) => {
          if (!r.ok) throw Error();
          return r.json();
        },
      ),
      fetch(`${api}/api/v1/languages`).then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      }),
      fetch(`${api}/api/v1/translators`).then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      }),
      fetch(`${api}/api/v1/overview`).then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      }),
    ])
      .then(([x, e, l, t, o]) => {
        if (live) {
          setData(x);
          setEditions(e);
          setLanguageRows(l.data);
          setTranslators(t.data);
          setOverview(o);
          setError("");
        }
      })
      .catch(() => {
        if (live) {
          setData(null);
          setError(
            "The local research API is unavailable. Start it with WORKS_JSONL=data/interim/works.jsonl make api.",
          );
        }
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [q]);
  return (
    <main className="shell">
      <aside>
        <div className="brand">
          <span className="mark">L</span>
          <span>
            Literary
            <br />
            Lineage
          </span>
        </div>
        <div className="section">RESEARCH</div>
        {nav.map((item, i) => (
          <Link
            className={i === 0 ? "active" : ""}
            href={item.href}
            key={item.name}
          >
            <span className="navicon">{item.icon}</span>
            {item.name}
          </Link>
        ))}
        <div className="asideFoot">
          SOURCE SNAPSHOT{" "}
          <b>{data?.snapshot ? "Open Library corpus" : "Not connected"}</b>
          <small>
            {data
              ? `${data.total} works loaded`
              : error || "Waiting for the API."}
          </small>
        </div>
      </aside>
      <section className="main" id="overview">
        <header>
          <div>
            <div className="eyebrow">RESEARCH WORKSPACE / OVERVIEW</div>
            <h1>Literary lineage</h1>
            <p>Discover how literature travels across languages.</p>
          </div>
          <button
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? "☼" : "◐"}
          </button>
        </header>
        <div className="notice">
          <span>i</span>
          <div>
            <b>
              {data
                ? "Source records and reviewer decisions are kept distinct"
                : "Source snapshot unavailable"}
            </b>
            <p>
              {data
                ? "Source fields are candidate assertions. Accepted links require a human review decision; linguistic expressions are not resolved in this release."
                : error || "Connecting to the local research API…"}
            </p>
          </div>
        </div>
        <div className="metrics">
          {[
            [
              "WORK RECORDS",
              data?.total ?? "—",
              "Matching source work records",
            ],
            [
              "EDITIONS",
              editions?.total ?? "—",
              "Matching source edition records",
            ],
            [
              "SOURCE TRANSLATION FIELDS",
              overview?.data.translation_field_candidates ?? "—",
              "Snapshot field count; not translation totals",
            ],
            [
              "REVIEWED TRANSLATION LINKS",
              overview?.data.confirmed_translation_links ?? "—",
              "Accepted local human review decisions",
            ],
          ].map(([x, y, note]) => (
            <article key={x}>
              <label>{x}</label>
              <strong>{busy ? "…" : y}</strong>
              <small>{note}</small>
            </article>
          ))}
        </div>
        <div className="content" id="works">
          <article className="graph">
            <div className="cardhead">
              <div>
                <label>OPEN LIBRARY WORKS</label>
                <h2>Starter corpus</h2>
              </div>
              <span>{data?.total ?? 0} records</span>
            </div>
            <label className="searchLabel" htmlFor="work-search">
              Search by title or Open Library ID
            </label>
            <input
              id="work-search"
              value={q}
              onChange={(e) => {
                setBusy(true);
                setQ(e.target.value);
              }}
              placeholder="Search works…"
            />
            <div className="workList" aria-live="polite">
              {busy ? (
                <p className="rowmuted">Loading source records…</p>
              ) : error ? (
                <p className="rowmuted">{error}</p>
              ) : data?.data.length ? (
                data.data.map((w) => (
                  <a
                    className="workrow"
                    href={`/works/${w.source_id.split("/").pop()}`}
                    key={w.source_id}
                  >
                    <span className="workdot">◈</span>
                    <span>
                      <b>{w.title}</b>
                      <small>
                        {w.source_id} · {w.source}
                      </small>
                    </span>
                    <span className="date">
                      {w.first_publish_date || "Date not recorded"}
                    </span>
                  </a>
                ))
              ) : (
                <p className="rowmuted">No works match this search.</p>
              )}
            </div>
          </article>
          <article className="snapshot">
            <label>EDITION LANGUAGE COVERAGE</label>
            <h2>Recorded languages</h2>
            <p className="rowmuted">
              Edition record counts by source language code. These are not
              translation totals or flows.
            </p>
            <div className="languageList">
              {languageRows.slice(0, 10).map((row) => (
                <div className="languageRow" key={row.language}>
                  <span>{row.language}</span>
                  <div className="barTrack">
                    <i
                      style={{
                        width: `${Math.max(4, Math.round((row.edition_records / Math.max(...languageRows.map((x) => x.edition_records), 1)) * 100))}%`,
                      }}
                    />
                  </div>
                  <b>{row.edition_records}</b>
                </div>
              ))}
            </div>
            <div className="graphNote">
              <b>Translator credit candidates</b>
              <span>
                Source-attributed mentions; identities are not merged or
                verified.
              </span>
              {translators.length ? (
                translators.slice(0, 6).map((person) => (
                  <div className="translatorRow" key={person.name_as_recorded}>
                    <strong>{person.name_as_recorded}</strong>
                    <small>
                      {person.candidate_credits} source credit
                      {person.candidate_credits === 1 ? "" : "s"} · identity
                      unresolved
                    </small>
                  </div>
                ))
              ) : (
                <small>No candidate credits appear in this corpus.</small>
              )}
            </div>
            <div className="graphNote">
              <b>No confirmed translation relationships</b>
              <span>
                Candidate edges require evidence review before confirmation.
              </span>
            </div>
          </article>
        </div>
        <footer>
          Evidence-led literary research{" "}
          <span>Every relationship will link back to its source.</span>
        </footer>
      </section>
    </main>
  );
}
