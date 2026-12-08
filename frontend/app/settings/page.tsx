"use client";

import Link from "next/link";
import { useState } from "react";

const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export default function SettingsPage() {
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    if (typeof document !== "undefined") {
      const current = document.documentElement.dataset.theme;
      if (current === "light" || current === "dark") return current;
    }
    return "dark";
  });

  function toggleTheme(next: "dark" | "light") {
    setTheme(next);
    document.documentElement.dataset.theme = next;
  }

  return (
    <main className="page">
      <header className="top">
        <div>
          <span className="eyebrow">PLATFORM · CONFIGURATION</span>
          <h1>Settings</h1>
          <p>Interface appearance and local API connection details.</p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      <section className="cards">
        <article className="card">
          <h2>Theme</h2>
          <p>Current theme: <code>{theme}</code></p>
          <div className="toolbar">
            <button onClick={() => toggleTheme("dark")}>Dark mode</button>
            <button onClick={() => toggleTheme("light")}>Light mode</button>
          </div>
        </article>
        <article className="card">
          <h2>API Endpoint</h2>
          <p><code>{api}</code></p>
        </article>
      </section>
    </main>
  );
}
