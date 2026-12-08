"""Normalize acquired Open Library records; preserve source identity and uncertainty."""
from __future__ import annotations
import json
import re
from pathlib import Path
from .core import assess_edition_translation, normalize_title, normalize_language
from .translators import extract_translator_credits, resolve_translator_identities
from .wikidata import load_wikidata_index

def normalize_snapshot(source: Path, output: Path, wikidata_dir: Path | None = Path("data/processed/wikidata")) -> dict:
    manifest_path=source/"manifest.json"; manifest=json.loads(manifest_path.read_text()); works=[]; editions=[]
    wikidata_index=load_wikidata_index(wikidata_dir)
    for row in manifest.get("records",[]):
        if row.get("kind")=="work":
            data=json.loads((source/(row["key"].rsplit("/",1)[-1]+".json")).read_text()); key=data.get("key"); title=data.get("title")
            if not isinstance(key,str) or not key.startswith("/works/OL") or not key.endswith("W") or not isinstance(title,str) or not title.strip(): continue
            wd=wikidata_index.get(key)
            works.append({"source":"openlibrary","source_id":key,"title":title,"normalized_title":normalize_title(title),"first_publish_date":data.get("first_publish_date"),"authors":data.get("authors",[]),"subjects":data.get("subjects",[]),"wikidata_qid":wd.get("work_qid") if wd else None,"source_manifest":str(manifest_path)})
        elif row.get("kind")=="edition":
            raw=(source/(row["key"].rsplit("/",1)[-1]+".json"))
            if not raw.exists(): continue
            data=json.loads(raw.read_text()); key=data.get("key"); title=data.get("title")
            if not isinstance(key,str) or not key.startswith("/books/OL") or not key.endswith("M"): continue
            languages=data.get("languages",[]); language_codes=[]
            for lang in languages:
                code=lang.get("key","").rsplit("/",1)[-1] if isinstance(lang,dict) else lang if isinstance(lang,str) else ""
                normalized=normalize_language(code)
                if normalized: language_codes.append(normalized)
            contributions=data.get("contributions",[]); by_statement=data.get("by_statement")
            wd_context=wikidata_index.get(str(row.get("work_key") or ""))
            extracted=extract_translator_credits({"source_id":key,"contributions":contributions,"by_statement":by_statement,"notes":data.get("notes"),"translation_statement":data.get("translation_statement")})
            credits=resolve_translator_identities(extracted["translator_credit_candidates"], wikidata_context=wd_context)
            edition={"source":"openlibrary","source_id":key,"work_source_id":row.get("work_key"),"title":title,"normalized_title":normalize_title(title) if isinstance(title,str) else "","publication_date":data.get("publish_date"),"languages":sorted(set(language_codes)),"contributions":contributions,"translator_credit_candidates":credits,"other_contributor_credits":extracted["other_contributor_credits"],"by_statement":by_statement,"translation_of":data.get("translation_of"),"translated_from":data.get("translated_from"),"notes":data.get("notes"),"source_url":row.get("url"),"source_manifest":str(manifest_path)}
            edition["translation_assessment"]=assess_edition_translation(edition, wikidata_context=wd_context)
            editions.append(edition)
    output.parent.mkdir(parents=True,exist_ok=True)
    for name,rows in (("works",works),("editions",editions)):
        target=output if name=="works" else output.with_name("editions.jsonl")
        with target.open("w") as f:
            for item in rows: f.write(json.dumps(item,ensure_ascii=False)+"\n")
    return {"work_records":len(works),"edition_records":len(editions),"works_output":str(output),"editions_output":str(output.with_name("editions.jsonl")),"translation_links_inferred":0}
