"""Idempotently load normalized records with source and snapshot provenance."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

def load_works(works_path: Path, manifest_path: Path, dsn: str | None=None, editions_path: Path | None=None) -> dict:
    try:
        import psycopg
        from psycopg.types.json import Jsonb
    except ImportError as e:
        raise RuntimeError("Install the optional database dependencies with: uv sync --extra database") from e
    dsn=dsn or os.environ.get("DATABASE_URL")
    if not dsn: raise RuntimeError("DATABASE_URL is required")
    manifest=json.loads(manifest_path.read_text())
    sha=hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    rows=[json.loads(line) for line in works_path.read_text().splitlines() if line.strip()]
    edition_rows=[json.loads(line) for line in editions_path.read_text().splitlines() if line.strip()] if editions_path and editions_path.exists() else []
    with psycopg.connect(dsn) as conn:
        snapshot_id=conn.execute("""INSERT INTO dataset_snapshots(source,source_revision,source_url,retrieved_at,sha256,byte_count,parser_version,configuration,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'active') ON CONFLICT DO NOTHING RETURNING id""",
            (manifest.get("source","Open Library"),None,"https://openlibrary.org",manifest["retrieved_at"],sha,sum(int(r.get("bytes",0)) for r in manifest.get("records",[])),"literary-lineage-normalizer/0.1",Jsonb({"manifest":str(manifest_path)}))).fetchone()
        if snapshot_id is None:
            snapshot_id=conn.execute("SELECT id FROM dataset_snapshots WHERE source=%s AND sha256=%s",(manifest.get("source","Open Library"),sha)).fetchone()[0]
        else: snapshot_id=snapshot_id[0]
        job_id=conn.execute("INSERT INTO ingestion_jobs(snapshot_id,mode,status,records_seen) VALUES (%s,'starter','running',%s) RETURNING id",(snapshot_id,len(rows)+len(edition_rows))).fetchone()[0]
        count=0; work_ids={}
        for row in rows:
            key=row["source_id"]
            original=Path("data/processed/starter")/(key.rsplit("/",1)[-1]+".json")
            raw=json.loads(original.read_text()) if original.exists() else row
            raw_id=conn.execute("INSERT INTO raw_source_records(snapshot_id,source_key,record) VALUES (%s,%s,%s) ON CONFLICT(snapshot_id,source_key) DO UPDATE SET record=EXCLUDED.record RETURNING id",(snapshot_id,key,Jsonb(raw))).fetchone()[0]
            entity_id=conn.execute("INSERT INTO source_entities(source,source_key,entity_type,raw_record_id) VALUES ('openlibrary',%s,'work',%s) ON CONFLICT(source,source_key) DO UPDATE SET raw_record_id=EXCLUDED.raw_record_id RETURNING id",(key,raw_id)).fetchone()[0]
            work_id=conn.execute("INSERT INTO works(source_entity_id,first_publish_date) VALUES (%s,%s) ON CONFLICT(source_entity_id) DO UPDATE SET first_publish_date=EXCLUDED.first_publish_date RETURNING id",(entity_id,row.get("first_publish_date"))).fetchone()[0]
            conn.execute("INSERT INTO work_titles(work_id,title,normalized_title,title_type) VALUES (%s,%s,%s,'primary') ON CONFLICT DO NOTHING",(work_id,row["title"],row.get("normalized_title")))
            work_ids[key]=work_id; count+=1
        for row in edition_rows:
            key=row["source_id"]; original=Path("data/processed/starter")/(key.rsplit("/",1)[-1]+".json"); raw=json.loads(original.read_text()) if original.exists() else row
            raw_id=conn.execute("INSERT INTO raw_source_records(snapshot_id,source_key,record) VALUES (%s,%s,%s) ON CONFLICT(snapshot_id,source_key) DO UPDATE SET record=EXCLUDED.record RETURNING id",(snapshot_id,key,Jsonb(raw))).fetchone()[0]
            entity_id=conn.execute("INSERT INTO source_entities(source,source_key,entity_type,raw_record_id) VALUES ('openlibrary',%s,'edition',%s) ON CONFLICT(source,source_key) DO UPDATE SET raw_record_id=EXCLUDED.raw_record_id RETURNING id",(key,raw_id)).fetchone()[0]
            work_id=work_ids.get(row.get("work_source_id"))
            edition_id=conn.execute("INSERT INTO editions(source_entity_id,source_work_id,publication_date,metadata) VALUES (%s,%s,%s,%s) ON CONFLICT(source_entity_id) DO UPDATE SET source_work_id=EXCLUDED.source_work_id,publication_date=EXCLUDED.publication_date,metadata=EXCLUDED.metadata RETURNING id",(entity_id,work_id,row.get("publication_date"),Jsonb({"title":row.get("title"),"translation_of":row.get("translation_of"),"translated_from":row.get("translated_from"),"source_url":row.get("source_url"),"by_statement":row.get("by_statement")}))).fetchone()[0]
            assessment=row.get("translation_assessment")
            expression_evidence={"source_id":key,"translation_assessment":assessment,"translation_of":row.get("translation_of"),"translated_from":row.get("translated_from")}
            conn.execute("""INSERT INTO edition_expression_candidates(edition_id,expression_id,snapshot_id,status,target_language_codes,evidence,methodology_version)
                VALUES (%s,NULL,%s,'unresolved',%s,%s,'expression-candidate-v1')
                ON CONFLICT (edition_id,snapshot_id) WHERE expression_id IS NULL
                DO UPDATE SET target_language_codes=EXCLUDED.target_language_codes,evidence=EXCLUDED.evidence,methodology_version=EXCLUDED.methodology_version""",
                (edition_id,snapshot_id,Jsonb(sorted(set(row.get("languages",[])))),Jsonb(expression_evidence)))
            if isinstance(assessment,dict):
                conn.execute("""INSERT INTO classification_results(edition_id,snapshot_id,result_label,heuristic_score,confidence_category,review_status,methodology_version,assessment)
                    VALUES (%s,%s,%s,%s,%s,%s,'source-evidence-v1',%s)
                    ON CONFLICT(edition_id,snapshot_id,methodology_version) DO UPDATE SET result_label=EXCLUDED.result_label,heuristic_score=EXCLUDED.heuristic_score,confidence_category=EXCLUDED.confidence_category,review_status=EXCLUDED.review_status,assessment=EXCLUDED.assessment""",
                    (edition_id,snapshot_id,assessment.get("label","unclassified_version"),int(assessment.get("confidence",0)),assessment.get("confidence_category","insufficient"),assessment.get("review_status","unreviewed"),Jsonb(assessment)))
            for language in row.get("languages",[]):
                conn.execute("INSERT INTO languages(code) VALUES (%s) ON CONFLICT DO NOTHING",(language,));conn.execute("INSERT INTO edition_languages(edition_id,language_code) VALUES (%s,%s) ON CONFLICT DO NOTHING",(edition_id,language))
            for credit in row.get("translator_credit_candidates",[]):
                conn.execute("INSERT INTO contributor_credits(edition_id,name_as_recorded,role,source_entity_id) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",(edition_id,credit["name_as_recorded"],"TRANSLATOR_CANDIDATE",entity_id))
            count+=1
        conn.execute("UPDATE ingestion_jobs SET status='succeeded',records_written=%s,finished_at=now() WHERE id=%s",(count,job_id))
        return {"snapshot_id":str(snapshot_id),"job_id":str(job_id),"works_written":len(rows),"editions_written":len(edition_rows),"total_records_written":count}
