"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type AttributionData = {
  editions_with_translator_candidates: number;
  total_editions: number;
  snapshot?: string | null;
};

const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function AttributionGapsPage() {
  const [data, setData] = useState<AttributionData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetch(`${api}/api/v1/analytics/attribution`)
      .then((r) => {
        if (!r.ok) throw new Error("Failed to load attribution analytics");
        return r.json();
      })
      .then((payload) => {
        if (live) {
          setData(payload);
          setError("");
        }
      })
      .catch(() => {
        if (live) setError("Local API unavailable.");
      });
    return () => {
      live = false;
    };
  }, []);

  const coverage =
    data && data.total_editions > 0
      ? ((data.editions_with_translator_candidates / data.total_editions) * 100).toFixed(1)
      : "0.0";

  return (
    <main className="page">
      <header className="top">
        <div>
          <span className="eyebrow">INTELLIGENCE · DATA QUALITY</span>
          <h1>Attribution Gaps</h1>
          <p>
            Tracks missing catalog attribution and translator metadata gaps across indexed editions.
          </p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      {error ? (
        <div className="notice" role="alert">{error}</div>
      ) : !data ? (
        <div className="notice" role="status">Loading attribution metrics…</div>
      ) : (
        <section className="cards">
          <article className="card">
            <span className="eyebrow">EDITIONS WITH CANDIDATE CREDITS</span>
            <strong>{data.editions_with_translator_candidates}</strong>
          </article>
          <article className="card">
            <span className="eyebrow">TOTAL INDEXED EDITIONS</span>
            <strong>{data.total_editions}</strong>
          </article>
          <article className="card">
            <span className="eyebrow">CANDIDATE COVERAGE</span>
            <strong>{coverage}%</strong>
          </article>
        </section>
      )}
    </main>
  );
}
