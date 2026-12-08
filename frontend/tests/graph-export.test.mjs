import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";
import {
  buildGEXF,
  buildGraphML,
  buildLineageJSON,
  buildRelationshipCSV,
} from "../app/lineage/exporters.ts";

const nodes = [
  {
    id: "/works/OL1W",
    label: 'Original <Story> & "Tale"',
    kind: "work",
    language: ["en"],
  },
  { id: "/books/OL1M", label: "Édition", kind: "edition", language: ["fr"] },
];
const edges = [
  {
    id: "edge/1",
    source: "/books/OL1M",
    target: "/works/OL1W",
    relationship: "TRANSLATION_OF",
    status: "reviewed_translation",
    evidence: [
      { type: "human_review_decision", reason: "Checked & verified <source>." },
    ],
  },
];
const metadata = {
  source_dataset: "Open Library",
  snapshot_identifier: "snapshot-1",
  snapshot_date: null,
  applied_filters: { relationship: "TRANSLATION_OF", search: "A & B" },
  confidence_threshold: "not applied",
  aggregation_definition: "Source links and reviewed candidates.",
  methodology_version: "lineage-graph-v1",
};

function parseXML(xml, expectedRoot) {
  const result = spawnSync(
    "python3",
    [
      "-c",
      "import sys, xml.etree.ElementTree as ET; print(ET.fromstring(sys.stdin.read()).tag)",
    ],
    { input: xml, encoding: "utf8" },
  );
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), expectedRoot);
}

test("GraphML is valid XML, uses safe node IDs, and retains source evidence and metadata", () => {
  const xml = buildGraphML(nodes, edges, metadata);
  parseXML(xml, "{http://graphml.graphdrawing.org/xmlns}graphml");
  assert.match(xml, /<node id="n1">/);
  assert.match(xml, /<node id="n2">/);
  assert.match(xml, /reviewed_translation/);
  assert.match(xml, /Checked &amp; verified &lt;source&gt;/);
  assert.match(xml, /snapshot-1/);
  assert.doesNotMatch(xml, /<node id="\/works/);
});

test("GEXF is valid XML and includes review, source, and export metadata", () => {
  const xml = buildGEXF(nodes, edges, metadata, "2026-12-05");
  parseXML(xml, "{http://gexf.net/1.3}gexf");
  assert.match(xml, /reviewed_translation/);
  assert.match(xml, /Checked &amp; verified &lt;source&gt;/);
  assert.match(xml, /lineage-graph-v1/);
  assert.match(xml, /snapshot-1/);
});

test("Lineage JSON includes metadata, nodes, and edges", () => {
  const raw = buildLineageJSON(nodes, edges, metadata, "2026-12-05T00:00:00.000Z");
  const parsed = JSON.parse(raw);
  assert.equal(parsed.metadata.snapshot_identifier, "snapshot-1");
  assert.equal(parsed.metadata.methodology_version, "lineage-graph-v1");
  assert.equal(parsed.metadata.exported_at, "2026-12-05T00:00:00.000Z");
  assert.equal(parsed.nodes.length, 2);
  assert.equal(parsed.edges.length, 1);
});

test("Relationship CSV includes metadata and escapes spreadsheet formulas", () => {
  const formulaNodes = [
    { id: "/works/OL1W", label: "=HYPERLINK(\"http://evil.example\")", kind: "work" },
    { id: "/books/OL1M", label: "+SUM(A1:A2)", kind: "edition" },
  ];
  const csv = buildRelationshipCSV(formulaNodes, edges, metadata);
  assert.match(csv, /^"edge_id","source_id","source_label"/);
  assert.match(csv, /"'=HYPERLINK/);
  assert.match(csv, /"'\+SUM\(A1:A2\)"/);
  assert.match(csv, /"snapshot-1"/);
  assert.match(csv, /"lineage-graph-v1"/);
});
