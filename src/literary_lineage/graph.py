"""Build graph topology only from explicit source links or reviewed edge records."""
from __future__ import annotations
import json
from pathlib import Path
import networkx as nx
from .core import normalize_title

def build_graph(works_path: Path, relationships_path: Path | None = None, editions_path: Path | None = None) -> dict:
    graph=nx.MultiDiGraph(); titles={}
    for line in works_path.read_text().splitlines():
        if not line.strip(): continue
        row=json.loads(line); key=row.get("source_id"); title=row.get("title","")
        if key:
            graph.add_node(key,kind="work",title=title,source=row.get("source","")); titles.setdefault(normalize_title(title),[]).append(key)
    candidate_edges=0; edition_links=0
    if editions_path and editions_path.exists():
        for line in editions_path.read_text().splitlines():
            if not line.strip(): continue
            row=json.loads(line); eid=row.get("source_id"); work=row.get("work_source_id")
            if not eid: continue
            graph.add_node(eid,kind="edition",title=row.get("title") or "",language=row.get("languages",[]),source=row.get("source","openlibrary"))
            if work in graph:
                graph.add_edge(eid,work,key="CATALOG_WORK_ASSOCIATION",relationship="CATALOG_WORK_ASSOCIATION",status="source_linked",evidence=[{"source_id":eid,"source_url":row.get("source_url"),"claim":"Open Library associates this edition record with this work; expression identity remains unresolved"}]);edition_links+=1
            # Open Library's untyped string field can identify a title, not a statement-quality entity URI.
            # Keep this as an unreviewed candidate and never count it as a confirmed translation.
            source_title=row.get("translation_of")
            targets=titles.get(normalize_title(source_title),[]) if isinstance(source_title,str) else []
            # Duplicate normalized work titles are ambiguous and remain unlinked.
            if len(targets)==1 and targets[0] != work:
                graph.add_edge(eid,targets[0],key="VERSION_CANDIDATE",relationship="RELATED_VERSION_OF",status="needs_review",evidence=[{"source_id":eid,"source_url":row.get("source_url"),"field":"translation_of","value":source_title,"match":"exact normalized work title"}]);candidate_edges+=1
    reviewed_edges=0
    if relationships_path and relationships_path.exists():
        for line in relationships_path.read_text().splitlines():
            if not line.strip(): continue
            edge=json.loads(line); source=edge.get("source"); target=edge.get("target"); evidence=edge.get("evidence")
            if source not in graph or target not in graph or not isinstance(evidence,list) or not evidence: continue
            graph.add_edge(source,target,key=edge.get("type","RELATED_VERSION_OF"),relationship=edge.get("type"),confidence=edge.get("confidence"),evidence=evidence,status=edge.get("status","unreviewed"));reviewed_edges+=1
    components=list(nx.weakly_connected_components(graph)); centrality=nx.degree_centrality(graph) if len(graph)>1 else {n:0.0 for n in graph.nodes}
    return {"nodes":graph.number_of_nodes(),"edges":graph.number_of_edges(),"catalog_work_associations":edition_links,"translation_candidates":candidate_edges,"reviewed_edges":reviewed_edges,"confirmed_translation_edges":sum(1 for _,_,d in graph.edges(data=True) if d.get("relationship")=="TRANSLATION_OF" and d.get("status")=="confirmed"),"weak_components":len(components),"largest_component":max(map(len,components),default=0),"centrality":centrality,"edge_sources":{"relationships":str(relationships_path) if relationships_path else None,"editions":str(editions_path) if editions_path else None},"note":"Catalog work associations are source assertions. Related-version candidates need review. Reviewed edition-to-expression and expression-to-work assignments require explicit decisions; translation-of edges require expression entities on both ends."}

def write_graph_report(works: Path, relationships: Path | None, output: Path, editions: Path | None=None) -> dict:
    report=build_graph(works,relationships,editions);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n");return report
