import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.graph import build_graph


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    return path


def test_graph_computes_pagerank_betweenness_communities_and_lineage_depth(tmp_path):
    works = _write_jsonl(
        tmp_path / "works.jsonl",
        [
            {"source_id": "/works/OL1W", "title": "L'Etranger", "first_publish_date": "1942"},
            {"source_id": "/works/OL2W", "title": "The Trial", "first_publish_date": "1925"},
        ],
    )
    editions = _write_jsonl(
        tmp_path / "editions.jsonl",
        [
            {"source_id": "/books/OL1M", "work_source_id": "/works/OL1W", "title": "The Stranger", "publication_date": "1946"},
            {"source_id": "/books/OL2M", "work_source_id": "/works/OL1W", "title": "Ajnabi", "publication_date": "1980", "translation_of": "The Trial"},
            {"source_id": "/books/OL3M", "work_source_id": "/works/OL2W", "title": "El Proceso", "publication_date": "1960"},
        ],
    )
    relationships = _write_jsonl(
        tmp_path / "relationships.jsonl",
        [
            {
                "source": "/books/OL1M",
                "target": "/books/OL2M",
                "type": "RELATED_VERSION_OF",
                "status": "reviewed",
                "evidence": [{"source_id": "review:1", "claim": "chain"}],
            }
        ],
    )

    report = build_graph(works, relationships_path=relationships, editions_path=editions)

    assert set(report["pagerank"].keys()) == {
        "/works/OL1W",
        "/works/OL2W",
        "/books/OL1M",
        "/books/OL2M",
        "/books/OL3M",
    }
    assert abs(sum(report["pagerank"].values()) - 1.0) < 1e-4
    assert report["betweenness_centrality"]["/books/OL2M"] > 0.0
    assert report["communities"]["count"] >= 1
    assert report["communities"]["modularity"] is not None
    assert report["reachability"]["reachable_counts"]["/books/OL1M"] >= 2
    assert report["reachability"]["max_reachable_nodes"] >= 2
    assert report["lineage_depth"]["is_acyclic"] is True
    assert report["lineage_depth"]["max_depth"] >= 2
    assert report["lineage_depth"]["work_depths"]["/works/OL2W"] >= 2
    assert report["consistency_checks"]["summary"]["is_consistent"] is True


def test_graph_flags_cycles_self_refs_dangling_chronology_types_and_duplicates(tmp_path):
    works = _write_jsonl(
        tmp_path / "works.jsonl",
        [
            {"source_id": "/works/OL1W", "title": "Original Work", "first_publish_date": "1950"},
            {"source_id": "/works/OL2W", "title": "Second Work", "first_publish_date": "1960"},
        ],
    )
    editions = _write_jsonl(
        tmp_path / "editions.jsonl",
        [
            {"source_id": "/books/OL1M", "work_source_id": "/works/OL1W", "title": "Early Edition", "publication_date": "1940"},
            {"source_id": "/books/OL2M", "work_source_id": "/works/OL_MISSING", "title": "Orphan Edition", "publication_date": "1970"},
        ],
    )
    relationships = _write_jsonl(
        tmp_path / "relationships.jsonl",
        [
            # Cycle between OL1W and OL2W + incompatible type for EDITION_OF
            {
                "source": "/works/OL1W",
                "target": "/works/OL2W",
                "type": "EDITION_OF",
                "status": "needs_review",
                "evidence": [{"source_id": "r1"}],
            },
            {
                "source": "/works/OL2W",
                "target": "/works/OL1W",
                "type": "TRANSLATION_OF",
                "status": "needs_review",
                "evidence": [{"source_id": "r2"}],
            },
            # Duplicate edge
            {
                "source": "/works/OL2W",
                "target": "/works/OL1W",
                "type": "TRANSLATION_OF",
                "status": "needs_review",
                "evidence": [{"source_id": "r3"}],
            },
            # Self-reference
            {
                "source": "/works/OL1W",
                "target": "/works/OL1W",
                "type": "TRANSLATION_OF",
                "status": "needs_review",
                "evidence": [{"source_id": "r4"}],
            },
            # Dangling endpoint
            {
                "source": "/works/OL1W",
                "target": "/works/OL999W",
                "type": "RELATED_VERSION_OF",
                "status": "needs_review",
                "evidence": [{"source_id": "r5"}],
            },
            # Missing evidence
            {
                "source": "/works/OL1W",
                "target": "/works/OL2W",
                "type": "RELATED_VERSION_OF",
                "status": "needs_review",
                "evidence": [],
            },
        ],
    )

    report = build_graph(works, relationships_path=relationships, editions_path=editions)
    checks = report["consistency_checks"]
    summary = checks["summary"]

    assert report["lineage_depth"]["is_acyclic"] is False
    assert summary["cycle_count"] == 1
    assert summary["self_reference_count"] == 1
    assert summary["dangling_reference_count"] == 3
    assert summary["chronological_implausibility_count"] >= 1
    assert summary["incompatible_entity_type_count"] >= 1
    assert summary["duplicate_edge_count"] == 1
    assert summary["is_consistent"] is False
