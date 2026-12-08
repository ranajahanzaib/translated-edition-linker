"""Build graph topology and NetworkX analytics from explicit source links and reviewed records."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import networkx as nx

from .core import normalize_title

_CHRONOLOGICAL_RELATIONSHIPS = {
    "CATALOG_WORK_ASSOCIATION",
    "EDITION_OF",
    "TRANSLATION_OF",
    "REVISION_OF",
    "REPRINT_OF",
    "ABRIDGEMENT_OF",
    "ADAPTATION_OF",
}

_EXPECTED_ENDPOINT_KINDS: dict[str, tuple[set[str], set[str]]] = {
    "CATALOG_WORK_ASSOCIATION": ({"edition"}, {"work"}),
    "EDITION_OF": ({"edition"}, {"expression", "work"}),
    "EXPRESSION_OF": ({"expression"}, {"work"}),
    "ORIGINAL_EXPRESSION_OF": ({"expression"}, {"work"}),
    "TRANSLATION_OF": ({"expression", "work"}, {"expression", "work"}),
    "REVISION_OF": ({"expression", "work"}, {"expression", "work"}),
    "REPRINT_OF": ({"edition"}, {"edition"}),
    "ABRIDGEMENT_OF": ({"expression", "edition"}, {"expression", "work"}),
    "ADAPTATION_OF": ({"expression", "edition"}, {"expression", "work"}),
    "AUTHORED_BY": ({"work", "expression"}, {"person"}),
    "TRANSLATED_BY": ({"expression", "edition"}, {"person"}),
    "EDITED_BY": ({"expression", "edition"}, {"person"}),
    "PUBLISHED_BY": ({"edition"}, {"publisher"}),
    "IN_LANGUAGE": ({"expression", "edition", "work"}, {"language"}),
    "RELATED_VERSION_OF": ({"edition", "expression", "work"}, {"edition", "expression", "work"}),
}


def _extract_year(value: Any) -> int | None:
    """Extract a 4-digit publication year when present without fabricating precision."""
    if isinstance(value, int):
        return value if 500 <= value <= 2100 else None
    if not isinstance(value, str):
        return None
    match = re.search(r"\b(1[0-9]{3}|20[0-9]{2}|2100|[5-9][0-9]{2})\b", value)
    return int(match.group(1)) if match else None


def _read_jsonl(path: Path | None) -> list[dict[str, Any]]:
    """Read non-empty JSONL lines from a path if it exists."""
    if path is None or not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text().splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _to_simple_digraph(graph: nx.MultiDiGraph) -> nx.DiGraph:
    """Project a MultiDiGraph into a weighted simple DiGraph for centrality metrics."""
    simple = nx.DiGraph()
    for node, attrs in graph.nodes(data=True):
        simple.add_node(node, **attrs)
    for u, v in graph.edges():
        if simple.has_edge(u, v):
            simple[u][v]["weight"] += 1.0
        else:
            simple.add_edge(u, v, weight=1.0)
    return simple


def _compute_centrality(graph: nx.MultiDiGraph, simple: nx.DiGraph) -> dict[str, Any]:
    """Compute degree, PageRank, and betweenness centrality safely for any graph size."""
    n = graph.number_of_nodes()
    if n == 0:
        return {"degree": {}, "pagerank": {}, "betweenness": {}}
    if n == 1:
        only = next(iter(graph.nodes()))
        return {
            "degree": {only: 0.0},
            "pagerank": {only: 1.0},
            "betweenness": {only: 0.0},
        }
    degree = {k: round(float(v), 6) for k, v in nx.degree_centrality(graph).items()}
    if simple.number_of_edges() == 0:
        uniform = round(1.0 / n, 6)
        pagerank = {node: uniform for node in graph.nodes()}
        betweenness = {node: 0.0 for node in graph.nodes()}
    else:
        try:
            raw_pagerank = nx.pagerank(simple, weight="weight")
        except ModuleNotFoundError:
            from networkx.algorithms.link_analysis.pagerank_alg import _pagerank_python

            raw_pagerank = _pagerank_python(simple, weight="weight")
        pagerank = {k: round(float(v), 6) for k, v in raw_pagerank.items()}
        betweenness = {
            k: round(float(v), 6)
            for k, v in nx.betweenness_centrality(simple, normalized=True).items()
        }
    return {"degree": degree, "pagerank": pagerank, "betweenness": betweenness}


def _compute_communities(graph: nx.MultiDiGraph) -> dict[str, Any]:
    """Detect communities on the undirected projection using greedy modularity."""
    if graph.number_of_nodes() == 0:
        return {"count": 0, "modularity": None, "groups": []}
    undirected = nx.Graph()
    for node, attrs in graph.nodes(data=True):
        undirected.add_node(node, **attrs)
    for u, v in graph.edges():
        if u != v:
            undirected.add_edge(u, v)
    if undirected.number_of_edges() == 0:
        groups = [[node] for node in sorted(undirected.nodes())]
        return {"count": len(groups), "modularity": None, "groups": groups}
    raw_communities = nx.community.greedy_modularity_communities(undirected)
    groups = sorted((sorted(c) for c in raw_communities), key=lambda g: (-len(g), g[0]))
    modularity = round(float(nx.community.modularity(undirected, raw_communities)), 6)
    return {"count": len(groups), "modularity": modularity, "groups": groups}


def _compute_reachability_and_depth(
    graph: nx.MultiDiGraph, simple: nx.DiGraph
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute directed reachability and acyclic lineage depth metrics."""
    nodes = sorted(graph.nodes())
    if not nodes:
        return (
            {"reachable_counts": {}, "max_reachable_nodes": 0, "mean_reachable_nodes": 0.0},
            {"max_depth": 0, "longest_path": [], "is_acyclic": True, "work_depths": {}},
        )

    reachable_counts = {
        node: len(nx.descendants(simple, node)) for node in nodes
    }
    max_reachable = max(reachable_counts.values(), default=0)
    mean_reachable = round(sum(reachable_counts.values()) / len(nodes), 4)
    reachability = {
        "reachable_counts": reachable_counts,
        "max_reachable_nodes": max_reachable,
        "mean_reachable_nodes": mean_reachable,
    }

    is_acyclic = nx.is_directed_acyclic_graph(simple)
    if is_acyclic:
        longest_path = nx.dag_longest_path(simple)
        max_depth = max(0, len(longest_path) - 1)
        dag = simple
    else:
        condensation = nx.condensation(simple)
        cond_path = nx.dag_longest_path(condensation)
        max_depth = max(0, len(cond_path) - 1)
        longest_path = []
        dag = condensation

    work_depths: dict[str, int] = {}
    if is_acyclic:
        for node, attrs in graph.nodes(data=True):
            if attrs.get("kind") == "work":
                ancestors = nx.ancestors(dag, node)
                if not ancestors:
                    work_depths[node] = 0
                else:
                    sub = dag.subgraph(ancestors | {node})
                    work_depths[node] = int(nx.dag_longest_path_length(sub))

    lineage_depth = {
        "max_depth": max_depth,
        "longest_path": longest_path,
        "is_acyclic": is_acyclic,
        "work_depths": work_depths,
    }
    return reachability, lineage_depth


def _run_consistency_checks(
    graph: nx.MultiDiGraph,
    simple: nx.DiGraph,
    self_references: list[dict[str, Any]],
    dangling_references: list[dict[str, Any]],
) -> dict[str, Any]:
    """Flag cycles, self-references, dangling refs, chronological issues, type mismatches, and duplicates."""
    cycles = [
        sorted_cycle
        for cycle in nx.simple_cycles(simple)
        if len(cycle) >= 2
        for sorted_cycle in [list(cycle)]
    ]
    cycles.sort(key=lambda c: (len(c), c[0]))

    chronological_implausibilities: list[dict[str, Any]] = []
    incompatible_entity_types: list[dict[str, Any]] = []
    seen_triples: dict[tuple[str, str, str], int] = {}
    duplicate_edges: list[dict[str, Any]] = []

    for u, v, data in graph.edges(data=True):
        rel = str(data.get("relationship") or "")
        triple = (u, v, rel)
        seen_triples[triple] = seen_triples.get(triple, 0) + 1

        u_kind = str(graph.nodes[u].get("kind") or "")
        v_kind = str(graph.nodes[v].get("kind") or "")
        expected = _EXPECTED_ENDPOINT_KINDS.get(rel)
        if expected is not None:
            allowed_src, allowed_dst = expected
            if u_kind not in allowed_src or v_kind not in allowed_dst:
                incompatible_entity_types.append(
                    {
                        "source": u,
                        "source_kind": u_kind,
                        "target": v,
                        "target_kind": v_kind,
                        "relationship": rel,
                    }
                )

        if rel in _CHRONOLOGICAL_RELATIONSHIPS:
            u_year = graph.nodes[u].get("year")
            v_year = graph.nodes[v].get("year")
            if isinstance(u_year, int) and isinstance(v_year, int) and u_year < v_year:
                chronological_implausibilities.append(
                    {
                        "source": u,
                        "target": v,
                        "relationship": rel,
                        "source_year": u_year,
                        "target_year": v_year,
                    }
                )

    for (u, v, rel), count in sorted(seen_triples.items()):
        if count > 1:
            duplicate_edges.append(
                {"source": u, "target": v, "relationship": rel, "count": count}
            )

    total_issues = (
        len(cycles)
        + len(self_references)
        + len(dangling_references)
        + len(chronological_implausibilities)
        + len(incompatible_entity_types)
        + len(duplicate_edges)
    )

    return {
        "cycles": cycles,
        "self_references": self_references,
        "dangling_references": dangling_references,
        "chronological_implausibilities": chronological_implausibilities,
        "incompatible_entity_types": incompatible_entity_types,
        "duplicate_edges": duplicate_edges,
        "summary": {
            "cycle_count": len(cycles),
            "self_reference_count": len(self_references),
            "dangling_reference_count": len(dangling_references),
            "chronological_implausibility_count": len(chronological_implausibilities),
            "incompatible_entity_type_count": len(incompatible_entity_types),
            "duplicate_edge_count": len(duplicate_edges),
            "total_issues": total_issues,
            "is_consistent": total_issues == 0,
        },
    }


def build_graph(
    works_path: Path,
    relationships_path: Path | None = None,
    editions_path: Path | None = None,
) -> dict[str, Any]:
    """Construct the bibliographic MultiDiGraph and compute topology, centrality, community, and consistency metrics."""
    graph = nx.MultiDiGraph()
    titles: dict[str, list[str]] = {}
    self_references: list[dict[str, Any]] = []
    dangling_references: list[dict[str, Any]] = []

    for row in _read_jsonl(works_path):
        key = row.get("source_id")
        title = row.get("title", "")
        if key:
            graph.add_node(
                key,
                kind=row.get("kind", "work"),
                title=title,
                source=row.get("source", ""),
                year=_extract_year(row.get("first_publish_date")),
            )
            titles.setdefault(normalize_title(title), []).append(key)

    candidate_edges = 0
    edition_links = 0
    for row in _read_jsonl(editions_path):
        eid = row.get("source_id")
        work = row.get("work_source_id")
        if not eid:
            continue
        graph.add_node(
            eid,
            kind="edition",
            title=row.get("title") or "",
            language=row.get("languages", []),
            source=row.get("source", "openlibrary"),
            year=_extract_year(row.get("publication_date")),
        )
        if work in graph:
            if eid == work:
                self_references.append(
                    {"node": eid, "relationship": "CATALOG_WORK_ASSOCIATION", "source": "editions"}
                )
            else:
                graph.add_edge(
                    eid,
                    work,
                    key="CATALOG_WORK_ASSOCIATION",
                    relationship="CATALOG_WORK_ASSOCIATION",
                    status="source_linked",
                    evidence=[
                        {
                            "source_id": eid,
                            "source_url": row.get("source_url"),
                            "claim": "Open Library associates this edition record with this work; expression identity remains unresolved",
                        }
                    ],
                )
                edition_links += 1
        elif isinstance(work, str) and work.strip():
            dangling_references.append(
                {
                    "source": eid,
                    "target": work,
                    "relationship": "CATALOG_WORK_ASSOCIATION",
                    "reason": "work_source_id not present in works dataset",
                }
            )

        # Open Library's untyped string field can identify a title, not a statement-quality entity URI.
        # Keep this as an unreviewed candidate and never count it as a confirmed translation.
        source_title = row.get("translation_of")
        targets = titles.get(normalize_title(source_title), []) if isinstance(source_title, str) else []
        # Duplicate normalized work titles are ambiguous and remain unlinked.
        if len(targets) == 1 and targets[0] != work:
            if eid == targets[0]:
                self_references.append(
                    {"node": eid, "relationship": "RELATED_VERSION_OF", "source": "editions"}
                )
            else:
                graph.add_edge(
                    eid,
                    targets[0],
                    key="VERSION_CANDIDATE",
                    relationship="RELATED_VERSION_OF",
                    status="needs_review",
                    evidence=[
                        {
                            "source_id": eid,
                            "source_url": row.get("source_url"),
                            "field": "translation_of",
                            "value": source_title,
                            "match": "exact normalized work title",
                        }
                    ],
                )
                candidate_edges += 1

    reviewed_edges = 0
    for edge in _read_jsonl(relationships_path):
        source = edge.get("source")
        target = edge.get("target")
        evidence = edge.get("evidence")
        rel_type = edge.get("type", "RELATED_VERSION_OF")
        if not isinstance(evidence, list) or not evidence:
            dangling_references.append(
                {
                    "source": source,
                    "target": target,
                    "relationship": rel_type,
                    "reason": "missing or empty evidence list",
                }
            )
            continue
        if source not in graph or target not in graph:
            dangling_references.append(
                {
                    "source": source,
                    "target": target,
                    "relationship": rel_type,
                    "reason": "endpoint node not present in graph",
                }
            )
            continue
        if source == target:
            self_references.append(
                {"node": source, "relationship": rel_type, "source": "relationships"}
            )
            continue
        graph.add_edge(
            source,
            target,
            relationship=rel_type,
            confidence=edge.get("confidence"),
            evidence=evidence,
            status=edge.get("status", "unreviewed"),
        )
        reviewed_edges += 1

    simple = _to_simple_digraph(graph)
    components = list(nx.weakly_connected_components(graph))
    centrality_metrics = _compute_centrality(graph, simple)
    communities = _compute_communities(graph)
    reachability, lineage_depth = _compute_reachability_and_depth(graph, simple)
    consistency_checks = _run_consistency_checks(
        graph, simple, self_references, dangling_references
    )

    return {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "catalog_work_associations": edition_links,
        "translation_candidates": candidate_edges,
        "reviewed_edges": reviewed_edges,
        "confirmed_translation_edges": sum(
            1
            for _, _, d in graph.edges(data=True)
            if d.get("relationship") == "TRANSLATION_OF" and d.get("status") == "confirmed"
        ),
        "weak_components": len(components),
        "largest_component": max(map(len, components), default=0),
        "centrality": centrality_metrics["degree"],
        "pagerank": centrality_metrics["pagerank"],
        "betweenness_centrality": centrality_metrics["betweenness"],
        "communities": communities,
        "reachability": reachability,
        "lineage_depth": lineage_depth,
        "consistency_checks": consistency_checks,
        "edge_sources": {
            "relationships": str(relationships_path) if relationships_path else None,
            "editions": str(editions_path) if editions_path else None,
        },
        "note": "Catalog work associations are source assertions. Related-version candidates need review. Reviewed edition-to-expression and expression-to-work assignments require explicit decisions; translation-of edges require expression entities on both ends.",
    }


def write_graph_report(
    works: Path,
    relationships: Path | None,
    output: Path,
    editions: Path | None = None,
) -> dict[str, Any]:
    """Build the graph report and write it to disk as formatted JSON."""
    report = build_graph(works, relationships, editions)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report
