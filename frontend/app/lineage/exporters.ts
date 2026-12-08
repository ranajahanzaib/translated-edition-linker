export type ExportNode = {
  id: string;
  label: string;
  kind: string;
  language?: string[];
};
export type ExportEdge = {
  id: string;
  source: string;
  target: string;
  relationship: string;
  status: string;
  evidence: Record<string, unknown>[];
};
export type ExportMetadata = {
  source_dataset: string;
  snapshot_identifier: string | null;
  snapshot_date: string | null;
  applied_filters: { relationship: string; search: string };
  confidence_threshold: string;
  aggregation_definition: string;
  methodology_version: string;
};

function xmlEscape(value: unknown) {
  return String(value ?? "")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, "�")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

function indexedNodes(nodes: ExportNode[]) {
  return new Map(nodes.map((node, index) => [node.id, `n${index + 1}`]));
}

export function buildGraphML(
  nodes: ExportNode[],
  edges: ExportEdge[],
  metadata: ExportMetadata,
) {
  const nodeIDs = indexedNodes(nodes);
  const nodeXML = nodes
    .map(
      (node) =>
        `<node id="${nodeIDs.get(node.id)}"><data key="node_source_id">${xmlEscape(node.id)}</data><data key="label">${xmlEscape(node.label)}</data><data key="kind">${xmlEscape(node.kind)}</data><data key="language">${xmlEscape(node.language?.join("; ") ?? "")}</data></node>`,
    )
    .join("");
  const edgeXML = edges
    .filter((edge) => nodeIDs.has(edge.source) && nodeIDs.has(edge.target))
    .map(
      (edge, index) =>
        `<edge id="e${index + 1}" source="${nodeIDs.get(edge.source)}" target="${nodeIDs.get(edge.target)}"><data key="relationship">${xmlEscape(edge.relationship)}</data><data key="review_status">${xmlEscape(edge.status)}</data><data key="edge_source_id">${xmlEscape(edge.source)}</data><data key="target_id">${xmlEscape(edge.target)}</data><data key="evidence">${xmlEscape(JSON.stringify(edge.evidence))}</data></edge>`,
    )
    .join("");
  const graphData = [
    ["source_dataset", metadata.source_dataset],
    ["snapshot_identifier", metadata.snapshot_identifier ?? ""],
    ["snapshot_date", metadata.snapshot_date ?? "not provided"],
    ["filters", JSON.stringify(metadata.applied_filters)],
    ["confidence_threshold", metadata.confidence_threshold],
    ["aggregation_definition", metadata.aggregation_definition],
    ["methodology_version", metadata.methodology_version],
  ]
    .map(([key, value]) => `<data key="${key}">${xmlEscape(value)}</data>`)
    .join("");
  return `<?xml version="1.0" encoding="UTF-8"?><graphml xmlns="http://graphml.graphdrawing.org/xmlns"><key id="source_dataset" for="graph" attr.name="source_dataset" attr.type="string"/><key id="snapshot_identifier" for="graph" attr.name="snapshot_identifier" attr.type="string"/><key id="snapshot_date" for="graph" attr.name="snapshot_date" attr.type="string"/><key id="filters" for="graph" attr.name="filters" attr.type="string"/><key id="confidence_threshold" for="graph" attr.name="confidence_threshold" attr.type="string"/><key id="aggregation_definition" for="graph" attr.name="aggregation_definition" attr.type="string"/><key id="methodology_version" for="graph" attr.name="methodology_version" attr.type="string"/><key id="node_source_id" for="node" attr.name="source_id" attr.type="string"/><key id="label" for="node" attr.name="label" attr.type="string"/><key id="kind" for="node" attr.name="kind" attr.type="string"/><key id="language" for="node" attr.name="language" attr.type="string"/><key id="relationship" for="edge" attr.name="relationship" attr.type="string"/><key id="review_status" for="edge" attr.name="review_status" attr.type="string"/><key id="edge_source_id" for="edge" attr.name="source_id" attr.type="string"/><key id="target_id" for="edge" attr.name="target_id" attr.type="string"/><key id="evidence" for="edge" attr.name="evidence" attr.type="string"/><graph id="literary-lineage" edgedefault="directed">${graphData}${nodeXML}${edgeXML}</graph></graphml>`;
}

export function buildGEXF(
  nodes: ExportNode[],
  edges: ExportEdge[],
  metadata: ExportMetadata,
  modifiedDate = new Date().toISOString().slice(0, 10),
) {
  const nodeIDs = indexedNodes(nodes);
  const nodeXML = nodes
    .map(
      (node) =>
        `<node id="${nodeIDs.get(node.id)}" label="${xmlEscape(node.label)}"><attvalues><attvalue for="source_id" value="${xmlEscape(node.id)}"/><attvalue for="kind" value="${xmlEscape(node.kind)}"/><attvalue for="language" value="${xmlEscape(node.language?.join("; ") ?? "")}"/></attvalues></node>`,
    )
    .join("");
  const edgeXML = edges
    .filter((edge) => nodeIDs.has(edge.source) && nodeIDs.has(edge.target))
    .map(
      (edge, index) =>
        `<edge id="e${index + 1}" source="${nodeIDs.get(edge.source)}" target="${nodeIDs.get(edge.target)}" label="${xmlEscape(edge.relationship)}"><attvalues><attvalue for="relationship" value="${xmlEscape(edge.relationship)}"/><attvalue for="review_status" value="${xmlEscape(edge.status)}"/><attvalue for="source_id" value="${xmlEscape(edge.source)}"/><attvalue for="target_id" value="${xmlEscape(edge.target)}"/><attvalue for="evidence" value="${xmlEscape(JSON.stringify(edge.evidence))}"/></attvalues></edge>`,
    )
    .join("");
  return `<?xml version="1.0" encoding="UTF-8"?><gexf xmlns="http://gexf.net/1.3" version="1.3"><meta lastmodifieddate="${xmlEscape(modifiedDate)}"><creator>Literary Lineage</creator><description>${xmlEscape(JSON.stringify(metadata))}</description></meta><graph mode="static" defaultedgetype="directed"><attributes class="node" mode="static"><attribute id="source_id" title="source_id" type="string"/><attribute id="kind" title="kind" type="string"/><attribute id="language" title="language" type="string"/></attributes><attributes class="edge" mode="static"><attribute id="relationship" title="relationship" type="string"/><attribute id="review_status" title="review_status" type="string"/><attribute id="source_id" title="source_id" type="string"/><attribute id="target_id" title="target_id" type="string"/><attribute id="evidence" title="evidence" type="string"/></attributes><nodes>${nodeXML}</nodes><edges>${edgeXML}</edges></graph></gexf>`;
}

function csvSafeCell(value: unknown): string {
  const raw = String(value ?? "").replace(/\r?\n/g, " ");
  const safe = /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function buildLineageJSON(
  nodes: ExportNode[],
  edges: ExportEdge[],
  metadata: ExportMetadata,
  exportedAt = new Date().toISOString(),
) {
  return JSON.stringify(
    {
      metadata: {
        ...metadata,
        exported_at: exportedAt,
      },
      nodes,
      edges,
    },
    null,
    2,
  );
}

export function buildRelationshipCSV(
  nodes: ExportNode[],
  edges: ExportEdge[],
  metadata: ExportMetadata,
) {
  const labels = new Map(nodes.map((node) => [node.id, node.label]));
  const header = [
    "edge_id",
    "source_id",
    "source_label",
    "target_id",
    "target_label",
    "relationship",
    "review_status",
    "evidence",
    "source_dataset",
    "snapshot_identifier",
    "snapshot_date",
    "methodology_version",
  ];
  const rows = edges.map((edge) =>
    [
      edge.id,
      edge.source,
      labels.get(edge.source) ?? "",
      edge.target,
      labels.get(edge.target) ?? "",
      edge.relationship,
      edge.status,
      JSON.stringify(edge.evidence ?? []),
      metadata.source_dataset,
      metadata.snapshot_identifier ?? "",
      metadata.snapshot_date ?? "",
      metadata.methodology_version,
    ]
      .map(csvSafeCell)
      .join(","),
  );
  return [header.map(csvSafeCell).join(","), ...rows].join("\n") + "\n";
}
