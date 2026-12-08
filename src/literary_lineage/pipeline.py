"""Normalize acquired Open Library records; preserve source identity and uncertainty."""
from __future__ import annotations
import json
import re
from pathlib import Path
from .core import assess_edition_translation, normalize_title, normalize_language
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
            contributions=data.get("contributions",[]); by_statement=data.get("by_statement"); credits=[]
            markers=("translator","translated by","translation by","translation","traduction","traduit","trad.","übersetzung","übersetzt","vertaling","vertaald","traduzione","traducido","traducción","перевод","переводчик","ترجمه","ترجمة","译","譯")
            statement=by_statement.casefold() if isinstance(by_statement,str) else ""
            for item in contributions:
                name=item if isinstance(item,str) else item.get("name") if isinstance(item,dict) else None
                role=item.get("role") if isinstance(item,dict) else None
                if isinstance(name,str) and not role:
                    match=re.match(r"^(.*?),\s*(translator|translation|translated by)$",name.strip(),re.I)
                    if match: name,role=match.group(1),match.group(2)
                if not isinstance(name,str) or not name.strip(): continue
                explicit_role=isinstance(role,str) and "translat" in role.casefold()
                name_tokens=set(normalize_title(name).split()); statement_tokens=set(normalize_title(statement).split()); statement_support=any(marker in statement for marker in markers) and bool(name_tokens) and name_tokens.issubset(statement_tokens)
                if explicit_role or statement_support:
                    credits.append({"name_as_recorded":name.strip(),"role_as_recorded":role,"extraction_method":"structured_role" if explicit_role else "by_statement_name_match","confidence_category":"source_attributed_candidate","evidence":{"source_id":key,"by_statement":by_statement if statement_support else None,"contribution":item}})
            edition={"source":"openlibrary","source_id":key,"work_source_id":row.get("work_key"),"title":title,"normalized_title":normalize_title(title) if isinstance(title,str) else "","publication_date":data.get("publish_date"),"languages":sorted(set(language_codes)),"contributions":contributions,"translator_credit_candidates":credits,"by_statement":by_statement,"translation_of":data.get("translation_of"),"translated_from":data.get("translated_from"),"notes":data.get("notes"),"source_url":row.get("url"),"source_manifest":str(manifest_path)}
            edition["translation_assessment"]=assess_edition_translation(edition, wikidata_context=wikidata_index.get(str(row.get("work_key") or "")))
            editions.append(edition)
    output.parent.mkdir(parents=True,exist_ok=True)
    for name,rows in (("works",works),("editions",editions)):
        target=output if name=="works" else output.with_name("editions.jsonl")
        with target.open("w") as f:
            for item in rows: f.write(json.dumps(item,ensure_ascii=False)+"\n")
    return {"work_records":len(works),"edition_records":len(editions),"works_output":str(output),"editions_output":str(output.with_name("editions.jsonl")),"translation_links_inferred":0}
