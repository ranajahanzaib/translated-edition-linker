#!/usr/bin/env python3
"""Fetch a reproducible, byte-bounded Open Library starter corpus (metadata only)."""
from __future__ import annotations
import argparse, hashlib, json, os, time, urllib.parse, urllib.request, re, unicodedata
from datetime import datetime, timezone
from pathlib import Path

SEEDS = ["The Little Prince", "The Stranger", "The Trial", "Crime and Punishment", "War and Peace", "The Metamorphosis", "Don Quixote", "One Hundred Years of Solitude", "The Divine Comedy", "The Odyssey", "The Brothers Karamazov", "The Count of Monte Cristo", "Les Misérables", "The Arabian Nights", "Journey to the West"]
BASE="https://openlibrary.org"

def norm(s: str) -> str:
    s=unicodedata.normalize("NFKD",s).casefold()
    s="".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w]+"," ",s).strip()

def request(url: str, limit: int) -> tuple[bytes,str]:
    req=urllib.request.Request(url,headers={"User-Agent":"LiteraryLineage/0.1 (open metadata research; contact via repository issues)","Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as res:
        if res.headers.get("Content-Length") and int(res.headers["Content-Length"])>limit: raise ValueError("response exceeds per-record byte cap")
        data=res.read(limit+1)
    if len(data)>limit: raise ValueError("response exceeded per-record byte cap")
    return data,hashlib.sha256(data).hexdigest()

def main():
    p=argparse.ArgumentParser(); p.add_argument("--out",type=Path,default=Path("data/processed/starter")); p.add_argument("--max-total-bytes",type=int,default=100_000_000); p.add_argument("--max-record-bytes",type=int,default=2_000_000); p.add_argument("--pause",type=float,default=0.25); p.add_argument("--edition-limit",type=int,default=50); a=p.parse_args()
    if a.edition_limit<0 or a.edition_limit>100: p.error("--edition-limit must be between 0 and 100")
    if a.max_total_bytes<=0 or a.max_total_bytes>4_800_000_000: p.error("--max-total-bytes must be positive and at most 4,800,000,000")
    a.out.mkdir(parents=True,exist_ok=True); used=0; manifest={"source":"Open Library","retrieved_at":datetime.now(timezone.utc).isoformat(),"records":[],"total_bytes":0}
    for title in SEEDS:
        if used>=a.max_total_bytes: break
        url=BASE+"/search.json?"+urllib.parse.urlencode({"title":title,"limit":10,"fields":"key,title,author_name,first_publish_year"})
        try:
            raw,digest=request(url,min(a.max_record_bytes,a.max_total_bytes-used)); used+=len(raw); search=json.loads(raw); manifest["records"].append({"kind":"search","query":title,"url":url,"sha256":digest,"bytes":len(raw)})
            docs=search.get("docs",[])
            if not docs: continue
            exact=next((d for d in docs if norm(d.get("title",""))==norm(title)),None)
            if exact is None:
                manifest["records"].append({"kind":"unresolved_seed","query":title,"candidates":[d.get("title") for d in docs[:5]],"reason":"No exact normalized title match; candidate was not ingested."})
                continue
            key=exact.get("key","")
            if not key.startswith("/works/OL") or not key.endswith("W"): continue
            wurl=BASE+key+".json"; raw,digest=request(wurl,min(a.max_record_bytes,a.max_total_bytes-used)); used+=len(raw); work=json.loads(raw)
            (a.out/(key.rsplit('/',1)[-1]+".json")).write_bytes(raw)
            manifest["records"].append({"kind":"work","key":key,"url":wurl,"sha256":digest,"bytes":len(raw),"title":work.get("title")})
            if a.edition_limit and used<a.max_total_bytes:
                eurl=BASE+key+"/editions.json?"+urllib.parse.urlencode({"limit":a.edition_limit})
                eraw,edigest=request(eurl,min(a.max_record_bytes,a.max_total_bytes-used)); used+=len(eraw); payload=json.loads(eraw)
                items=payload.get("entries",[]); saved=0
                for edition in items:
                    ekey=edition.get("key")
                    if not isinstance(ekey,str) or not ekey.startswith("/books/OL") or not ekey.endswith("M"): continue
                    fname=ekey.rsplit("/",1)[-1]+".json"; edata=json.dumps(edition,ensure_ascii=False,separators=(",",":" )).encode()
                    if used+len(edata)>a.max_total_bytes: break
                    (a.out/fname).write_bytes(edata); used+=len(edata); saved+=1
                    manifest["records"].append({"kind":"edition","key":ekey,"work_key":key,"url":eurl,"sha256":hashlib.sha256(edata).hexdigest(),"bytes":len(edata),"title":edition.get("title")})
                manifest["records"].append({"kind":"edition_page","work_key":key,"url":eurl,"sha256":edigest,"bytes":len(eraw),"reported_count":payload.get("size"),"saved_count":saved,"limit":a.edition_limit})
        except Exception as e:
            manifest["records"].append({"kind":"error","query":title,"message":str(e)})
        time.sleep(max(0,a.pause))
    manifest["total_bytes"]=used
    (a.out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(f"Saved {sum(r.get('kind')=='work' for r in manifest['records'])} real work records ({used} bytes) to {a.out}")
if __name__=="__main__": main()
