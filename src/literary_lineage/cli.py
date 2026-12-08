import argparse, json, sys
from pathlib import Path
from .core import Evidence, classify_translation
from .pipeline import normalize_snapshot
from .graph import write_graph_report
from .wikidata import extract
from .postgres import load_works
from .attribution import build_attribution_report
from .evaluation import evaluate_classifier, load_benchmark

def main():
    p=argparse.ArgumentParser(description="Literary Lineage source-backed processing tools")
    sub=p.add_subparsers(dest="command",required=True)
    n=sub.add_parser("normalize"); n.add_argument("--source",type=Path,default=Path("data/processed/starter")); n.add_argument("--output",type=Path,default=Path("data/interim/works.jsonl"))
    g=sub.add_parser("graph"); g.add_argument("--works",type=Path,default=Path("data/interim/works.jsonl")); g.add_argument("--relationships",type=Path); g.add_argument("--output",type=Path,default=Path("data/processed/graph-report.json")); g.add_argument("--editions",type=Path,default=Path("data/interim/editions.jsonl"))
    w=sub.add_parser("wikidata"); w.add_argument("--works",type=Path,default=Path("data/interim/works.jsonl")); w.add_argument("--output",type=Path,default=Path("data/processed/wikidata")); w.add_argument("--batch-size",type=int,default=5); w.add_argument("--max-bytes",type=int,default=20_000_000)
    db=sub.add_parser("load-postgres"); db.add_argument("--works",type=Path,default=Path("data/interim/works.jsonl")); db.add_argument("--manifest",type=Path,default=Path("data/processed/starter/manifest.json")); db.add_argument("--editions",type=Path,default=Path("data/interim/editions.jsonl"))
    attr=sub.add_parser("attribution"); attr.add_argument("--editions",type=Path,default=Path("data/interim/editions.jsonl")); attr.add_argument("--works",type=Path,default=Path("data/interim/works.jsonl")); attr.add_argument("--output",type=Path)
    ev=sub.add_parser("evaluate"); ev.add_argument("--benchmark",type=Path,default=Path("data/benchmarks/translation_benchmark.jsonl")); ev.add_argument("--output",type=Path)
    c=sub.add_parser("classify"); c.add_argument("--source-language"); c.add_argument("--target-language")
    a=p.parse_args()
    if a.command=="normalize": print(json.dumps(normalize_snapshot(a.source,a.output),indent=2)); return
    if a.command=="graph": print(json.dumps(write_graph_report(a.works,a.relationships,a.output,a.editions),indent=2)); return
    if a.command=="wikidata": print(json.dumps(extract(a.works,a.output,a.batch_size,max_bytes=a.max_bytes),indent=2)); return
    if a.command=="load-postgres": print(json.dumps(load_works(a.works,a.manifest,editions_path=a.editions),indent=2)); return
    if a.command=="attribution":
        report=build_attribution_report(a.editions,a.works)
        if a.output:
            a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        print(json.dumps(report,indent=2)); return
    if a.command=="evaluate":
        report=evaluate_classifier(load_benchmark(a.benchmark))
        if a.output:
            a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        print(json.dumps(report,indent=2)); return
    payload=json.load(sys.stdin); result=classify_translation([Evidence.model_validate(item) for item in payload],a.source_language,a.target_language); print(result.model_dump_json(indent=2))
if __name__=="__main__": main()
