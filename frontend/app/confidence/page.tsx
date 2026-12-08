"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type ConfidencePayload = {
  distribution: Record<string, number>;
  snapshot?: string | null;
};

const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function RelationshipConfidencePage() {
  const [data, setData] = useState<ConfidencePayload | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetch(`${api}/api/v1/analytics/confidence`)
      .then((r) => {
        if (!r.ok) throw new Error("Failed to load confidence distribution");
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

  return (
    <main className="page">
      <header className="top">
        <div>
          <span className="eyebrow">INTELLIGENCE · EVIDENCE</span>
          <h1>Relationship Confidence</h1>
          <p>
            Distribution of heuristic confidence categories across indexed edition assessments.
          </p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      {error ? (
        <div className="notice" role="alert">{error}</div>
      ) : !data ? (
        <div className="notice" role="status">Loading confidence distribution…</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Confidence Category</th>
              <th>Edition Count</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(data.distribution).map(([category, count]) => (
              <tr key={category}>
                <td><code>{category}</code></td>
                <td>{count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
