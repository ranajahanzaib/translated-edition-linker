import Link from "next/link";

export default function MethodologyPage() {
  return (
    <main className="page">
      <header className="top">
        <div>
          <span className="eyebrow">PLATFORM · DOCUMENTATION</span>
          <h1>Methodology</h1>
          <p>
            Evidence-backed bibliographic modeling for works, expressions, editions, and translator credits.
          </p>
        </div>
        <Link href="/">← Overview</Link>
      </header>
      <section className="cards">
        <article className="card">
          <h2>Work, Expression, and Edition Separation</h2>
          <p>
            A literary work represents the underlying creation, an expression represents a linguistic realization, and an edition represents a specific publication. Editions are never conflated with distinct translations.
          </p>
        </article>
        <article className="card">
          <h2>Heuristic Confidence</h2>
          <p>
            Confidence scores (0–100) summarize independent supporting and contradictory evidence groups. They are inspectable heuristics, not calibrated statistical probabilities.
          </p>
        </article>
        <article className="card">
          <h2>Provenance &amp; Review</h2>
          <p>
            Unreviewed catalog assertions remain provisional until confirmed by a reviewer. Contradictory assertions are preserved rather than silently discarded.
          </p>
        </article>
      </section>
    </main>
  );
}
