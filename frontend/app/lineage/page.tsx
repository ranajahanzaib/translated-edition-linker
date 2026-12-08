"use client";

import cytoscape, {
  type Core,
  type ElementDefinition,
  type EventObject,
} from "cytoscape";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  buildGEXF,
  buildGraphML,
  buildLineageJSON,
  buildRelationshipCSV,
  type ExportMetadata,
} from "./exporters";

type Node = { id: string; label: string; kind: string; language?: string[] };
type Edge = {
  id: string;
  source: string;
  target: string;
  relationship: string;
  status: string;
  evidence: Record<string, unknown>[];
};
type Graph = {
  nodes: Node[];
  edges: Edge[];
  totalNodes: number;
  totalEdges: number;
  truncated: boolean;
  snapshot?: string;
  note: string;
};
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";
function downloadFile(name: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function csvCell(value: unknown) {
  let text = String(value ?? "");
  if (/^[\s]*[=+@-]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function LineageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const workId = searchParams.get("work_id") ?? "";
  const container = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [selected, setSelected] = useState<Node | Edge | null>(null);
  const [kind, setKind] = useState("all");
  const [search, setSearch] = useState("");
  const [layout, setLayout] = useState("cose");
  const [collapseEditions, setCollapseEditions] = useState(false);
  const [showMinimap, setShowMinimap] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [error, setError] = useState("");
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({ limit: "500" });
    if (workId) query.set("work_id", workId);
    fetch(`${api}/api/v1/graph?${query}`)
      .then(async (response) => {
        if (!response.ok)
          throw new Error(
            "The graph API is unavailable. Start the API after ingesting the starter corpus.",
          );
        return response.json() as Promise<Graph>;
      })
      .then((value) => {
        if (active) setGraph(value);
      })
      .catch((reason) => {
        if (active)
          setError(
            reason instanceof Error
              ? reason.message
              : "Could not load the graph.",
          );
      });
    return () => {
      active = false;
    };
  }, [workId]);

  const matchedNodeIds = useMemo(
    () =>
      new Set(
        (graph?.nodes ?? [])
          .filter(
            (node) =>
              !search.trim() ||
              node.label
                .toLocaleLowerCase()
                .includes(search.trim().toLocaleLowerCase()) ||
              node.id
                .toLocaleLowerCase()
                .includes(search.trim().toLocaleLowerCase()),
          )
          .map((node) => node.id),
      ),
    [graph, search],
  );
  const visibleEdges = useMemo(
    () =>
      (graph?.edges ?? []).filter(
        (edge) =>
          (kind === "all" || edge.relationship === kind) &&
          (!search.trim() ||
            matchedNodeIds.has(edge.source) ||
            matchedNodeIds.has(edge.target)),
      ),
    [graph, kind, matchedNodeIds, search],
  );
  const visibleNodes = useMemo(() => {
    const connected = new Set(
      visibleEdges.flatMap((edge) => [edge.source, edge.target]),
    );
    return (graph?.nodes ?? []).filter(
      (node) =>
        (!collapseEditions || node.kind !== "edition") &&
        (connected.has(node.id) ||
          (!visibleEdges.length &&
            Boolean(search.trim()) &&
            matchedNodeIds.has(node.id))),
    );
  }, [collapseEditions, graph, matchedNodeIds, search, visibleEdges]);
  const elements = useMemo<ElementDefinition[]>(() => {
    if (!graph) return [];
    return [
      ...visibleNodes.map((node) => ({
        data: { ...node, label: node.label || node.id, kind: node.kind },
      })),
      ...visibleEdges.map((edge) => ({
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          label: edge.relationship,
          status: edge.status,
          relationship: edge.relationship,
          evidence: edge.evidence,
        },
      })),
    ];
  }, [graph, visibleEdges, visibleNodes]);

  function exportMetadata(): ExportMetadata {
    return {
      source_dataset: "Open Library",
      snapshot_identifier: graph?.snapshot ?? null,
      snapshot_date: null,
      applied_filters: { relationship: kind, search },
      confidence_threshold: "not applied",
      aggregation_definition:
        "Catalog edition-to-work associations, unresolved related-version candidates, and reviewed edition-to-expression and expression-to-work assignments.",
      methodology_version: "expression-lineage-v2",
    };
  }

  function exportJSON() {
    if (!graph) return;
    downloadFile(
      "literary-lineage-graph.json",
      JSON.stringify(
        {
          ...exportMetadata(),
          exportedAt: new Date().toISOString(),
          methodology:
            "Catalog work associations and related-version candidates retain source evidence. Reviewed expression identities are represented by edition-to-expression and expression-to-work edges. A source title assertion alone never establishes a translation edge.",
          nodes: visibleNodes,
          edges: visibleEdges,
          truncated: graph.truncated,
        },
        null,
        2,
      ),
      "application/json",
    );
  }

  function exportCSV() {
    if (!graph) return;
    const metadata = exportMetadata();
    const rows = [
      [
        "relationship_id",
        "relationship",
        "source_id",
        "source_title",
        "target_id",
        "target_title",
        "review_status",
        "evidence",
        "source_dataset",
        "snapshot_identifier",
        "snapshot_date",
        "applied_filters",
        "confidence_threshold",
        "aggregation_definition",
        "methodology_version",
      ],
    ];
    for (const edge of visibleEdges) {
      rows.push([
        edge.id,
        edge.relationship,
        edge.source,
        graph.nodes.find((node) => node.id === edge.source)?.label ?? "",
        edge.target,
        graph.nodes.find((node) => node.id === edge.target)?.label ?? "",
        edge.status,
        JSON.stringify(edge.evidence),
        metadata.source_dataset,
        metadata.snapshot_identifier ?? "",
        "",
        JSON.stringify(metadata.applied_filters),
        metadata.confidence_threshold,
        metadata.aggregation_definition,
        metadata.methodology_version,
      ]);
    }
    downloadFile(
      "literary-lineage-relationships.csv",
      rows.map((row) => row.map(csvCell).join(",")).join("\r\n"),
      "text/csv;charset=utf-8",
    );
  }

  function exportPNG() {
    if (!cy.current) return;
    const link = document.createElement("a");
    link.href = cy.current.png({
      full: true,
      scale: 2,
      bg: theme === "dark" ? "#101311" : "#f4f3ef",
    });
    link.download = "literary-lineage-graph.png";
    link.click();
    downloadFile(
      "literary-lineage-graph-metadata.json",
      JSON.stringify(
        {
          ...exportMetadata(),
          exported_at: new Date().toISOString(),
          rendered_graph_only: true,
        },
        null,
        2,
      ),
      "application/json",
    );
  }

  function exportGraphML() {
    if (!graph) return;
    downloadFile(
      "literary-lineage.graphml",
      buildGraphML(visibleNodes, visibleEdges, exportMetadata()),
      "application/graphml+xml;charset=utf-8",
    );
  }

  function exportGEXF() {
    if (!graph) return;
    downloadFile(
      "literary-lineage.gexf",
      buildGEXF(visibleNodes, visibleEdges, exportMetadata()),
      "application/gexf+xml;charset=utf-8",
    );
  }

  function exportLineageJSON() {
    if (!graph) return;
    downloadFile(
      "literary-lineage.json",
      buildLineageJSON(visibleNodes, visibleEdges, exportMetadata()),
      "application/json;charset=utf-8",
    );
  }

  function exportRelationshipCSV() {
    if (!graph) return;
    downloadFile(
      "literary-lineage-relationships.csv",
      buildRelationshipCSV(visibleNodes, visibleEdges, exportMetadata()),
      "text/csv;charset=utf-8",
    );
  }

  function exportSVG() {
    if (!cy.current) return;
    const nodes = cy.current.nodes();
    const edges = cy.current.edges();
    const bb = cy.current.elements().boundingBox();
    const pad = 40;
    const w = Math.max(400, Math.round(bb.w + pad * 2));
    const h = Math.max(300, Math.round(bb.h + pad * 2));
    const ox = bb.x1 - pad;
    const oy = bb.y1 - pad;
    const edgeLines = edges
      .map((e) => {
        const s = e.source().position();
        const t = e.target().position();
        return `<line x1="${(s.x - ox).toFixed(1)}" y1="${(s.y - oy).toFixed(1)}" x2="${(t.x - ox).toFixed(1)}" y2="${(t.y - oy).toFixed(1)}" stroke="#64748b" stroke-width="1.2" opacity="0.7"/>`;
      })
      .join("");
    const nodeCircles = nodes
      .map((n) => {
        const p = n.position();
        const label = String(n.data("label") ?? n.id())
          .replaceAll("&", "&amp;")
          .replaceAll("<", "&lt;")
          .replaceAll(">", "&gt;");
        return `<g><circle cx="${(p.x - ox).toFixed(1)}" cy="${(p.y - oy).toFixed(1)}" r="8" fill="#8b9bff"/><text x="${(p.x - ox + 11).toFixed(1)}" y="${(p.y - oy + 4).toFixed(1)}" font-size="10" fill="#edf2f9">${label}</text></g>`;
      })
      .join("");
    const svg = `<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><rect width="100%" height="100%" fill="#090c12"/>${edgeLines}${nodeCircles}</svg>`;
    downloadFile("literary-lineage.svg", svg, "image/svg+xml;charset=utf-8");
  }

  function highlightPath() {
    if (!cy.current || !selected || !("kind" in selected)) return;
    const node = cy.current.getElementById(selected.id);
    if (node.empty()) return;
    const hood = node.closedNeighborhood().union(node.closedNeighborhood().closedNeighborhood());
    cy.current.elements().style("opacity", 0.2);
    hood.style("opacity", 1);
  }

  function resetHighlight() {
    cy.current?.elements().style("opacity", 1);
  }

  function toggleFullscreen() {
    const el = container.current?.parentElement;
    if (!el) return;
    if (!document.fullscreenElement) {
      void el.requestFullscreen?.().then(() => setIsFullscreen(true)).catch(() => {});
    } else {
      void document.exitFullscreen?.().then(() => setIsFullscreen(false)).catch(() => {});
    }
  }

  useEffect(() => {
    if (!container.current || !graph) return;
    const instance = cytoscape({
      container: container.current,
      elements,
      minZoom: 0.2,
      maxZoom: 3,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            color: theme === "dark" ? "#edf1e9" : "#202820",
            "font-size": 9,
            "min-zoomed-font-size": 20,
            "text-wrap": "wrap",
            "text-max-width": 112,
            "text-valign": "bottom",
            "text-margin-y": 7,
            width: 26,
            height: 26,
            "background-color": "#91ae89",
            "border-width": 1,
            "border-color": "#d4e0c9",
          },
        },
        {
          selector: 'node[kind = "work"]',
          style: {
            width: 42,
            height: 42,
            "background-color": "#d8b96f",
            "border-color": "#b89143",
            "font-size": 12,
            "min-zoomed-font-size": 7,
            "font-weight": "bold",
          },
        },
        {
          selector: 'node[kind = "edition"]',
          style: {
            label: "",
            shape: "round-rectangle",
            width: 20,
            height: 16,
            "background-color": "#779bba",
            "border-color": "#bad0e1",
          },
        },
        {
          selector: 'node[kind = "expression"]',
          style: {
            shape: "diamond",
            width: 32,
            height: 32,
            "background-color": "#a78bc7",
            "border-color": "#d4c1e8",
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.4,
            "line-color": theme === "dark" ? "#647262" : "#788575",
            "target-arrow-color": theme === "dark" ? "#647262" : "#788575",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            opacity: 0.8,
          },
        },
        {
          selector: 'edge[status = "needs_review"]',
          style: {
            "line-style": "dashed",
            "line-color": theme === "dark" ? "#d8b96f" : "#8a6b2d",
            "target-arrow-color": theme === "dark" ? "#d8b96f" : "#8a6b2d",
            opacity: 0.9,
          },
        },
        {
          selector: 'edge[status = "reviewed_assignment"]',
          style: {
            "line-style": "solid",
            width: 2.4,
            "line-color": theme === "dark" ? "#89c79b" : "#36764b",
            "target-arrow-color": theme === "dark" ? "#89c79b" : "#36764b",
            opacity: 1,
          },
        },
        {
          selector: 'edge[status = "rejected_candidate"]',
          style: {
            "line-style": "dotted",
            "line-color": theme === "dark" ? "#a6a9a4" : "#777a75",
            "target-arrow-color": theme === "dark" ? "#a6a9a4" : "#777a75",
            opacity: 0.7,
          },
        },
        {
          selector: 'edge[status = "reviewed_reclassification"]',
          style: {
            "line-style": "solid",
            "line-color": theme === "dark" ? "#8eb8dc" : "#426e98",
            "target-arrow-color": theme === "dark" ? "#8eb8dc" : "#426e98",
            opacity: 1,
          },
        },
        {
          selector: 'edge[status = "unresolved"]',
          style: {
            "line-style": "dashed",
            "line-color": theme === "dark" ? "#d49b74" : "#985b34",
            "target-arrow-color": theme === "dark" ? "#d49b74" : "#985b34",
            opacity: 0.85,
          },
        },
        {
          selector: ":selected",
          style: {
            "border-width": 3,
            "border-color": "#f4d789",
            "line-color": "#f4d789",
            "target-arrow-color": "#f4d789",
          },
        },
      ] as unknown as cytoscape.StylesheetJson,
      layout: (layout === "chronological" || layout === "language-cluster"
        ? {
            name: "preset",
            animate: false,
            fit: true,
            padding: 36,
            positions: (node: cytoscape.NodeSingular) => {
              const idx = visibleNodes.findIndex((n) => n.id === node.id());
              if (layout === "chronological") {
                const col = node.data("kind") === "work" ? 0 : 1;
                return { x: col * 360 + (idx % 5) * 30, y: idx * 36 };
              }
              const langs = (node.data("language") as string[] | undefined) ?? [];
              const langKey = langs[0] ?? "other";
              const bucket = [...langKey].reduce((acc, ch) => acc + ch.charCodeAt(0), 0) % 6;
              return { x: bucket * 220 + (idx % 4) * 40, y: Math.floor(idx / 4) * 55 };
            },
          }
        : {
            name: layout,
            animate: false,
            fit: true,
            padding: 36,
            ...(layout === "cose"
              ? {
                  nodeRepulsion: () => 5000,
                  idealEdgeLength: () => 90,
                  gravity: 0.18,
                }
              : {}),
          }) as cytoscape.LayoutOptions,
    });
    cy.current = instance;
    const updateEditionLabels = () => {
      instance
        .nodes('[kind = "edition"]')
        .style("label", instance.zoom() >= 1.8 ? "data(label)" : "");
    };
    instance.on("zoom", updateEditionLabels);
    updateEditionLabels();
    instance.on("tap", "node", (event: EventObject) =>
      setSelected(event.target.data() as Node),
    );
    instance.on("tap", "edge", (event: EventObject) => {
      const edge = graph.edges.find((item) => item.id === event.target.id());
      if (edge) setSelected(edge);
    });
    return () => {
      instance.destroy();
      cy.current = null;
    };
  }, [elements, graph, layout, theme]);

  return (
    <main className="lineagePage">
      <div className="lineageTop">
        <Link href="/">← Overview</Link>
        <div>
          <span>LINEAGE EXPLORER</span>
          <button
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? "☼" : "◐"}
          </button>
        </div>
      </div>
      <header className="lineageHeader">
        <div>
          <div className="eyebrow">EVIDENCE-BACKED RELATIONSHIPS</div>
          <h1>Translation lineage</h1>
          <p>
            Explore catalog associations, reviewed expressions, and unverified
            relationship candidates.
          </p>
        </div>
        <div className="lineageActions">
          <label>
            SEARCH GRAPH
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Title or source ID"
            />
          </label>
          <label>
            RELATIONSHIP
            <select
              value={kind}
              onChange={(event) => setKind(event.target.value)}
            >
              <option value="all">All relationships</option>
              <option value="CATALOG_WORK_ASSOCIATION">
                Catalog work association
              </option>
              <option value="RELATED_VERSION_OF">
                Related-version candidate
              </option>
              <option value="EDITION_OF">Edition of expression</option>
              <option value="EXPRESSION_OF">Expression of work</option>
            </select>
          </label>
          <label>
            LAYOUT
            <select
              value={layout}
              onChange={(event) => setLayout(event.target.value)}
            >
              <option value="cose">Force directed</option>
              <option value="concentric">Radial</option>
              <option value="breadthfirst">Hierarchy</option>
              <option value="chronological">Chronological</option>
              <option value="language-cluster">Language cluster</option>
              <option value="circle">Circular</option>
            </select>
          </label>
          <button onClick={() => cy.current?.fit(undefined, 36)}>
            Fit graph
          </button>
          <button onClick={() => setCollapseEditions((v) => !v)}>
            {collapseEditions ? "Expand editions" : "Collapse editions"}
          </button>
          <button onClick={highlightPath} disabled={!selected || !("kind" in selected)}>
            2-hop path
          </button>
          <button onClick={resetHighlight}>Reset highlight</button>
          <button onClick={() => setShowMinimap((v) => !v)}>
            {showMinimap ? "Hide minimap" : "Show minimap"}
          </button>
          <button onClick={toggleFullscreen}>
            {isFullscreen ? "Exit fullscreen" : "Fullscreen"}
          </button>
        </div>
      </header>
      {error ? (
        <div className="lineageError" role="alert">
          {error}
        </div>
      ) : !graph ? (
        <div className="lineageError" role="status">
          Loading source graph…
        </div>
      ) : (
        <>
          <div className="lineageNotice">
            <b>
              {visibleNodes.length} of {graph.totalNodes} records shown ·{" "}
              {visibleEdges.length} relationships
            </b>
            <span>
              {workId
                ? `Focused on ${workId}.`
                : search || kind !== "all"
                  ? "Filtered view of the current starter corpus."
                  : graph.truncated
                    ? "This bounded graph is truncated."
                    : "All records in the current starter corpus are shown."}{" "}
              Dashed links need review; solid green links have an accepted
              review decision. Select a link to inspect its full evidence and
              decision history state.
            </span>
            {workId && (
              <button
                onClick={() => {
                  router.replace("/lineage");
                }}
              >
                Show full corpus
              </button>
            )}
            <div className="exportActions">
              <button onClick={exportJSON}>Export JSON</button>
              <button onClick={exportCSV}>Export CSV</button>
              <button onClick={exportGraphML}>Export GraphML</button>
              <button onClick={exportGEXF}>Export GEXF</button>
              <button onClick={exportLineageJSON}>Export JSON</button>
              <button onClick={exportRelationshipCSV}>Export CSV</button>
              <button onClick={exportPNG}>Export PNG</button>
              <button onClick={exportSVG}>Export SVG</button>
            </div>
          </div>
          <section
            className="lineageWorkspace"
            aria-label="Interactive relationship graph"
          >
            <div
              className="cyCanvas"
              ref={container}
              role="img"
              aria-label="Interactive network of literary works, editions, expressions, catalog associations, and candidate relationships"
            />
            <aside className="inspector">
              <div className="eyebrow">INSPECTOR</div>
              {selected ? (
                <>
                  <h2>
                    {"relationship" in selected
                      ? selected.relationship.replaceAll("_", " ")
                      : selected.label}
                  </h2>
                  <p className="inspectorId">{selected.id}</p>
                  {"relationship" in selected ? (
                    <>
                      <div className="inspectorItem">
                        <b>Review status</b>
                        <span>{selected.status.replaceAll("_", " ")}</span>
                      </div>
                      <div className="inspectorItem">
                        <b>From → to</b>
                        <span>
                          {selected.source} → {selected.target}
                        </span>
                      </div>
                      <div className="inspectorItem">
                        <b>Evidence and review history</b>
                        <pre className="evidenceBlock">
                          {selected.evidence.length
                            ? JSON.stringify(selected.evidence, null, 2)
                            : "No evidence record provided."}
                        </pre>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="inspectorItem">
                        <b>Entity type</b>
                        <span>{selected.kind}</span>
                      </div>
                      <div className="inspectorItem">
                        <b>Language codes</b>
                        <span>
                          {selected.language?.join(", ") || "Not recorded"}
                        </span>
                      </div>
                      <div className="inspectorItem">
                        <b>Source record</b>
                        {selected.kind === "expression" ? (
                          <span>
                            Created by a local reviewer; its assignments are
                            shown in the graph.
                          </span>
                        ) : (
                          <a
                            href={`https://openlibrary.org${selected.id}`}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Open Library record ↗
                          </a>
                        )}
                      </div>
                    </>
                  )}
                </>
              ) : (
                <p className="inspectorEmpty">
                  Select a node or relationship to inspect its source record and
                  review state.
                </p>
              )}
            </aside>
          </section>
          <section className="relationshipTable">
            <div>
              <div className="eyebrow">ACCESSIBLE ALTERNATIVE</div>
              <h2>Relationships in this view</h2>
            </div>
            <div className="tableScroll">
              <table>
                <thead>
                  <tr>
                    <th>Relationship</th>
                    <th>Source</th>
                    <th>Target</th>
                    <th>Review status</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleEdges.slice(0, 100).map((edge) => (
                    <tr key={edge.id}>
                      <td>{edge.relationship.replaceAll("_", " ")}</td>
                      <td>
                        {graph.nodes.find((node) => node.id === edge.source)
                          ?.label ?? edge.source}
                      </td>
                      <td>
                        {graph.nodes.find((node) => node.id === edge.target)
                          ?.label ?? edge.target}
                      </td>
                      <td>{edge.status.replaceAll("_", " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!visibleEdges.length && (
                <p className="inspectorEmpty">
                  No relationships match these filters.
                </p>
              )}
              {visibleEdges.length > 100 && (
                <p className="inspectorEmpty">
                  Showing first 100 of {visibleEdges.length} relationships.
                </p>
              )}
            </div>
          </section>
          <p className="graphFootnote">
            {graph.note} Purple diamonds are reviewed expression groups. A solid
            assignment edge records reviewer grouping, not independent source
            corroboration.
          </p>
        </>
      )}
    </main>
  );
}

export default function LineagePage() {
  return (
    <Suspense fallback={<main className="lineageShell" />}>
      <LineageContent />
    </Suspense>
  );
}
