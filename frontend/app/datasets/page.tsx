"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Dataset = {
  id: string;
  source: string;
  retrieved_at?: string;
  record_count?: number;
  status?: string;
};

const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function DatasetsPage() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetch(`${api}/api/v1/datasets`)
      .then((r) => {
        if (!r.ok) throw new Error("Failed to load datasets");
        return r.json();
      })
      .then((payload) => {
        if (live) {
          setDatasets(payload.data ?? []);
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
          <span className="eyebrow">PLATFORM · PROVENANCE</span>
          <h1>Datasets</h1>
          <p>Indexed source snapshots and ingestion manifests.</p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      {error ? (
        <div className="notice" role="alert">{error}</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Snapshot ID</th>
              <th>Source</th>
              <th>Retrieved At</th>
              <th>Records</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {datasets.map((d) => (
              <tr key={d.id}>
                <td><code>{d.id}</code></td>
                <td>{d.source}</td>
                <td>{d.retrieved_at ?? "—"}</td>
                <td>{d.record_count ?? "—"}</td>
                <td>{d.status ?? "active"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
