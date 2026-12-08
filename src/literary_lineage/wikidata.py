"""Bounded Wikidata SPARQL extraction keyed only by known Open Library IDs."""
from __future__ import annotations
import hashlib, json, re, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
ENDPOINT="https://query.wikidata.org/sparql"
ENTITY_ENDPOINT="https://www.wikidata.org/w/api.php"
QUERY_VERSION="openlibrary-work-translation-statements-v2"
ENTITY_VERSION="wikidata-selected-entities-v1"


def _query_for(batch: list[str]) -> str:
    vals=" ".join('"'+x+'"' for x in batch)
    return f'''SELECT ?olid ?work ?workLabel ?version ?versionLabel ?translator ?translatorLabel ?languageLabel ?date ?statement ?rank ?reference WHERE {{ VALUES ?olid {{ {vals} }} ?work wdt:P648 ?olid . OPTIONAL {{ ?work p:P747 ?statement . ?statement ps:P747 ?version; wikibase:rank ?rank . OPTIONAL {{ ?statement pq:P655 ?translator }} OPTIONAL {{ ?version wdt:P407 ?language }} OPTIONAL {{ ?statement pq:P577 ?date }} OPTIONAL {{ ?statement prov:wasDerivedFrom ?ref . ?ref pr:P854 ?reference }} }} SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}'''

def _read_bounded(response, cap: int) -> bytes:
    payload=response.read(cap+1)
    if len(payload)>cap: raise ValueError("response exceeded configured byte cap")
    return payload

def _canonical_sha256(value) -> str:
    canonical=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    return hashlib.sha256(canonical).hexdigest()

def _open_with_retry(request, cap: int, pause: float, attempts: int=4) -> bytes:
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request,timeout=45) as response:
                return _read_bounded(response,cap)
        except urllib.error.HTTPError as error:
            retryable=error.code==429 or error.code in {500,502,503,504}
            if not retryable or attempt+1==attempts: raise
            raw=error.headers.get("Retry-After","")
            try:
                retry_after=float(raw)
            except ValueError:
                try: retry_after=(parsedate_to_datetime(raw)-datetime.now(timezone.utc)).total_seconds()
                except (TypeError,ValueError,OverflowError): retry_after=0.0
            if retry_after>60:
                raise
            retry_after=max(0.0,retry_after)
            time.sleep(max(retry_after,pause*(2**attempt)))
    raise RuntimeError("request retry loop ended unexpectedly")

def _candidate_entity_ids(output: Path) -> list[str]:
    found=set()
    for path in sorted(output.glob("batch-*.json")):
        try: rows=json.loads(path.read_text()).get("results",[])
        except (OSError,json.JSONDecodeError,AttributeError): continue
        for row in rows:
            if not isinstance(row,dict): continue
            for name in ("work","version","translator"):
                value=row.get(name,{}).get("value","") if isinstance(row.get(name),dict) else ""
                match=re.fullmatch(r"https?://www\.wikidata\.org/entity/(Q[1-9][0-9]*)",value)
                if match: found.add(match.group(1))
    return sorted(found)

def _fetch_entity_batches(output: Path, state: dict, batch_size: int, pause: float, max_bytes: int, total: int) -> tuple[int,int,int]:
    ids=_candidate_entity_ids(output)
    if state.get("entity_version") != ENTITY_VERSION:
        state["done_entity_ids"]=[]
        state["entity_version"]=ENTITY_VERSION
    done_ids={value for value in state.get("done_entity_ids",[]) if isinstance(value,str)}
    for path in output.glob("entities-*.json"):
        try:
            item=json.loads(path.read_text())
            if item.get("entity_version") != ENTITY_VERSION: continue
            stored=item.get("entities",[])
            done_ids.update(entity["id"] for entity in stored if isinstance(entity,dict) and isinstance(entity.get("id"),str) and not entity.get("missing"))
        except (OSError,json.JSONDecodeError,AttributeError):
            continue
    state["done_entity_ids"]=sorted(done_ids)
    completed=0; fetched=0; entity_bytes=0
    for offset in range(0,len(ids),batch_size):
        batch=[qid for qid in ids[offset:offset+batch_size] if qid not in done_ids]
        if not batch: continue
        batch_key=hashlib.sha256((ENTITY_VERSION+"\n"+"\n".join(batch)).encode()).hexdigest()[:16]
        remaining=max_bytes-total
        if remaining<=0: break
        params={"action":"wbgetentities","format":"json","formatversion":"2","props":"info|claims","ids":"|".join(batch)}
        request=urllib.request.Request(ENTITY_ENDPOINT+"?"+urllib.parse.urlencode(params),headers={"User-Agent":"LiteraryLineage/0.1 (bounded academic metadata extraction)","Accept":"application/json"})
        try:
            payload=_open_with_retry(request,min(5_000_000,remaining),pause)
            parsed=json.loads(payload)
            entities=parsed.get("entities",[])
            if isinstance(entities,dict): entities=list(entities.values())
            if not isinstance(entities,list): raise ValueError("Wikidata entity response has no entity collection")
            returned={entity.get("id") for entity in entities if isinstance(entity,dict) and isinstance(entity.get("id"),str) and not entity.get("missing")}
            if not returned.issubset(set(batch)): raise ValueError("Wikidata returned an entity outside the requested identifier batch")
            item={"entity_version":ENTITY_VERSION,"batch":batch,"retrieved_at":datetime.now(timezone.utc).isoformat(),"bytes":len(payload),"response_sha256":hashlib.sha256(payload).hexdigest(),"data_sha256":_canonical_sha256(entities),"entities":entities}
            path=output/f"entities-{batch_key}.json"; temporary=path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(item,ensure_ascii=False,indent=2)+"\n"); temporary.replace(path)
            total+=len(payload); entity_bytes+=len(payload); fetched+=len(returned); completed+=1; done_ids.update(returned); state["done_entity_ids"]=sorted(done_ids)
        except urllib.error.HTTPError as error:
            state.setdefault("errors",[]).append({"kind":"entity_batch","batch":batch,"error":str(error),"retry_after":error.headers.get("Retry-After")})
            if error.code==429 or error.code>=500: break
        except Exception as error:
            state.setdefault("errors",[]).append({"kind":"entity_batch","batch":batch,"error":str(error)})
        (output/"checkpoint.json").write_text(json.dumps(state,indent=2)+"\n")
        time.sleep(max(1.0,pause))
    return completed,fetched,entity_bytes

def extract(works: Path, output: Path, batch_size: int=5, pause: float=1.2, max_bytes: int=20_000_000) -> dict:
    if not 1<=batch_size<=10: raise ValueError("batch_size must be between 1 and 10")
    if not 0<=pause<=60: raise ValueError("pause must be between 0 and 60 seconds")
    if not 1<=max_bytes<=4_800_000_000: raise ValueError("max_bytes must be between 1 and 4,800,000,000")
    records=[json.loads(x) for x in works.read_text().splitlines() if x.strip()]
    ids=sorted({match.group(0).rsplit("/",1)[-1] for x in records if isinstance(x,dict) and isinstance(x.get("source_id"),str) and (match:=re.fullmatch(r"/works/OL[1-9][0-9]*W",x["source_id"]))})
    output.mkdir(parents=True,exist_ok=True); checkpoint=output/"checkpoint.json"; state=json.loads(checkpoint.read_text()) if checkpoint.exists() else {"done":[],"errors":[]}
    batch_files=list(output.glob("batch-*.json"))
    entity_files=list(output.glob("entities-*.json"))
    total=sum(p.stat().st_size for p in batch_files+entity_files); got=0
    completed_this_version=sum(1 for path in batch_files if json.loads(path.read_text()).get("query_version")==QUERY_VERSION)
    for offset in range(0,len(ids),batch_size):
        batch=ids[offset:offset+batch_size]; batch_key=hashlib.sha256((QUERY_VERSION+"\n"+"\n".join(batch)).encode()).hexdigest()[:16]
        if batch_key in state["done"]: continue
        if total>=max_bytes: break
        query=_query_for(batch)
        req=urllib.request.Request(ENDPOINT+"?"+urllib.parse.urlencode({"query":query,"format":"json"}),headers={"User-Agent":"LiteraryLineage/0.1 (bounded academic metadata extraction)","Accept":"application/sparql-results+json"})
        try:
            payload=_open_with_retry(req,min(5_000_000,max_bytes-total),pause)
            parsed=json.loads(payload); results=parsed.get("results",{}).get("bindings",[])
            item={"batch":batch,"query_version":QUERY_VERSION,"retrieved_at":datetime.now(timezone.utc).isoformat(),"query_sha256":hashlib.sha256(query.encode()).hexdigest(),"response_sha256":hashlib.sha256(payload).hexdigest(),"data_sha256":_canonical_sha256(results),"bytes":len(payload),"results":results}
            (output/f"batch-{batch_key}.json").write_text(json.dumps(item,ensure_ascii=False,indent=2)+"\n"); total+=len(payload);got+=len(item["results"]);state["done"].append(batch_key);completed_this_version+=1
        except urllib.error.HTTPError as e:
            state["errors"].append({"batch":batch,"error":str(e),"retry_after":e.headers.get("Retry-After")})
            checkpoint.write_text(json.dumps(state,indent=2)+"\n")
            if e.code==429 or e.code>=500: break
        except Exception as e:
            state["errors"].append({"batch":batch,"error":str(e)})
        checkpoint.write_text(json.dumps(state,indent=2)+"\n"); time.sleep(max(1.0,pause))
    checkpoint.write_text(json.dumps(state,indent=2)+"\n")
    entities_completed,entities_fetched,entity_bytes=_fetch_entity_batches(output,state,batch_size,pause,max_bytes,total)
    checkpoint.write_text(json.dumps(state,indent=2)+"\n")
    return {"candidate_ids":len(ids),"completed_batches":completed_this_version,"rows_fetched_this_run":got,"entity_ids":len(_candidate_entity_ids(output)),"entity_batches_fetched_this_run":entities_completed,"entities_fetched_this_run":entities_fetched,"entity_bytes_fetched_this_run":entity_bytes,"bytes_stored":total+entity_bytes,"errors":len(state["errors"]),"output":str(output)}


def _qid_from_uri(uri: str) -> str | None:
    match = re.fullmatch(r"https?://www\.wikidata\.org/entity/(Q[1-9][0-9]*)", uri or "")
    return match.group(1) if match else None


def load_wikidata_index(wikidata_dir: Path | None) -> dict[str, dict[str, Any]]:
    """Load extracted Wikidata SPARQL batches and entity claims indexed by Open Library work key."""
    if wikidata_dir is None or not wikidata_dir.exists():
        return {}

    entities_by_qid: dict[str, dict[str, Any]] = {}
    for path in sorted(wikidata_dir.glob("entities-*.json")):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for entity in payload.get("entities", []):
            if isinstance(entity, dict) and isinstance(entity.get("id"), str) and not entity.get("missing"):
                entities_by_qid[entity["id"]] = entity

    index: dict[str, dict[str, Any]] = {}
    for path in sorted(wikidata_dir.glob("batch-*.json")):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for row in payload.get("results", []):
            if not isinstance(row, dict):
                continue
            olid = (row.get("olid") or {}).get("value") if isinstance(row.get("olid"), dict) else None
            if not isinstance(olid, str) or not olid.strip():
                continue
            work_key = f"/works/{olid.strip()}" if not olid.startswith("/works/") else olid.strip()
            work_qid = _qid_from_uri((row.get("work") or {}).get("value", "") if isinstance(row.get("work"), dict) else "")
            version_qid = _qid_from_uri((row.get("version") or {}).get("value", "") if isinstance(row.get("version"), dict) else "")
            translator_qid = _qid_from_uri((row.get("translator") or {}).get("value", "") if isinstance(row.get("translator"), dict) else "")
            translator_label = (row.get("translatorLabel") or {}).get("value") if isinstance(row.get("translatorLabel"), dict) else None
            language_label = (row.get("languageLabel") or {}).get("value") if isinstance(row.get("languageLabel"), dict) else None
            rank_uri = (row.get("rank") or {}).get("value", "") if isinstance(row.get("rank"), dict) else ""
            rank = rank_uri.rsplit("#", 1)[-1].replace("Rank", "").lower() if rank_uri else "normal"
            reference_url = (row.get("reference") or {}).get("value") if isinstance(row.get("reference"), dict) else None

            entry = index.setdefault(
                work_key,
                {
                    "work_qid": work_qid,
                    "lastrevid": (entities_by_qid.get(work_qid or "") or {}).get("lastrevid"),
                    "statements": [],
                },
            )
            if work_qid and not entry["work_qid"]:
                entry["work_qid"] = work_qid
                entry["lastrevid"] = (entities_by_qid.get(work_qid) or {}).get("lastrevid")

            if version_qid or translator_qid or language_label:
                version_entity = entities_by_qid.get(version_qid or "") or {}
                entry["statements"].append(
                    {
                        "property": "P747",
                        "version_qid": version_qid,
                        "version_lastrevid": version_entity.get("lastrevid"),
                        "translator_qid": translator_qid,
                        "translator_label": translator_label,
                        "language_label": language_label,
                        "rank": rank,
                        "reference_url": reference_url,
                    }
                )
    return index
