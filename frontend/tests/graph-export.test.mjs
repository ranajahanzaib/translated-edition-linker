import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";
import { buildGEXF, buildGraphML } from "../app/lineage/exporters.ts";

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
