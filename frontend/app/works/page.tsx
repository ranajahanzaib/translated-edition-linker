"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Work = {
  source_id: string;
  title: string;
  source: string;
  first_publish_date?: string | null;
};

const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function WorksCatalogPage() {
  const [q, setQ] = useState("");
  const [works, setWorks] = useState<Work[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetch(`${api}/api/v1/works?limit=50&q=${encodeURIComponent(q)}`)
      .then((r) => {
        if (!r.ok) throw new Error("Failed to load works");
        return r.json();
      })
      .then((payload) => {
        if (live) {
          setWorks(payload.data ?? []);
          setTotal(payload.total ?? 0);
          setError("");
        }
      })
      .catch(() => {
        if (live) setError("Local API unavailable.");
      });
    return () => {
      live = false;
    };
  }, [q]);

  return (
    <main className="page">
      <header className="top">
        <div>
          <span className="eyebrow">RESEARCH · CATALOG</span>
          <h1>Work Explorer</h1>
          <p>Searchable catalog of indexed literary works ({total} matching).</p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      <div className="toolbar">
        <input
          type="search"
          placeholder="Filter works by title or ID..."
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Filter works"
        />
      </div>
      {error ? (
        <div className="notice" role="alert">{error}</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Title</th>
              <th>Source ID</th>
              <th>First Published</th>
              <th>Lineage</th>
            </tr>
          </thead>
          <tbody>
            {works.map((w) => {
              const shortId = w.source_id.replace("/works/", "");
              return (
                <tr key={w.source_id}>
                  <td>
                    <Link href={`/works/${shortId}`}>{w.title}</Link>
                  </td>
                  <td><code>{w.source_id}</code></td>
                  <td>{w.first_publish_date ?? "—"}</td>
                  <td>
                    <Link href={`/lineage?work=${encodeURIComponent(w.source_id)}`}>
                      View lineage
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </main>
  );
}
