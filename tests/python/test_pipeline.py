import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from literary_lineage.core import Evidence, EvidenceType, assess_edition_translation, classify_translation, normalize_language, normalize_title
from literary_lineage.graph import build_graph

def evidence(kind): return Evidence(evidence_type=kind,source="test fixture",source_id="fixture:1")

def test_title_normalization_handles_unicode_and_punctuation():
    assert normalize_title("  L’Étranger: A Novel! ") == "l etranger a novel"

def test_language_aliases_normalize_and_unknown_stays_explicit():
    assert normalize_language("French") == "fr"
    assert normalize_language("ur") == "ur"
    assert normalize_language("not a language") is None

def test_explicit_translation_from_one_source_is_only_a_possible_translation():
    r=classify_translation([evidence(EvidenceType.EXPLICIT_TRANSLATION)],"fr","en")
    assert (r.label,r.confidence,r.confidence_category)==("possible_translation",50,"low")
    assert len(r.supporting_evidence)==1 and r.independent_support_groups==1

def test_edition_link_alone_does_not_prove_an_ordinary_edition_or_translation():
    r=classify_translation([evidence(EvidenceType.EDITION_LINK)],"fr","fr")
    assert r.label=="unclassified_version" and r.confidence==0

def test_conflicting_evidence_stays_unresolved():
    r=classify_translation([evidence(EvidenceType.EXPLICIT_TRANSLATION),evidence(EvidenceType.CONTRADICTORY)],"fr","en")
    assert r.label=="unresolved" and r.confidence==15
    assert len(r.supporting_evidence)==1 and len(r.contradictory_evidence)==1

def test_independent_sources_can_support_translation_without_being_probability():
    rows=[
        Evidence(evidence_type=EvidenceType.EXPLICIT_TRANSLATION,source="Open Library",source_id="/books/OL1M"),
        Evidence(evidence_type=EvidenceType.DOCUMENTED_LANGUAGE_PAIR,source="Wikidata",source_id="Q1"),
        Evidence(evidence_type=EvidenceType.COMPATIBLE_WORK_IDENTITY,source="WorldCat",source_id="oclc:1"),
    ]
    r=classify_translation(rows,"fr","en")
    assert r.label=="supported_translation" and r.confidence==85
    assert r.confidence_category=="high" and r.independent_support_groups==3
    assert "not a calibrated probability" in r.score_method

def test_fields_from_one_source_record_do_not_accumulate_as_independent_support():
    rows=[
        Evidence(evidence_type=EvidenceType.EXPLICIT_TRANSLATION,source="Open Library",source_id="/books/OL1M"),
        Evidence(evidence_type=EvidenceType.DOCUMENTED_LANGUAGE_PAIR,source="Open Library",source_id="/books/OL1M"),
        Evidence(evidence_type=EvidenceType.COMPATIBLE_WORK_IDENTITY,source="Open Library",source_id="/books/OL1M"),
    ]
    r=classify_translation(rows,"fr","en")
    assert r.confidence==50 and r.independent_support_groups==1
    assert r.label=="possible_translation"

def test_operational_assessment_keeps_catalog_assertion_provisional_and_auditable():
    row=assess_edition_translation({
        "source_id":"/books/OL9M",
        "translation_of":"The Stranger",
        "translated_from":[{"key":"/languages/fre"}],
        "languages":[{"key":"/languages/eng"}],
        "translator_credit_candidates":[{"name_as_recorded":"Ada Translator"}],
    })
    assert row["label"]=="possible_translation"
    assert row["confidence"]==40
    assert row["review_status"]=="needs_review"
    assert row["source_languages"]==["fr"] and row["target_languages"]==["en"]
    assert row["independent_support_groups"]==1
    assert row["evidence"][0]["source_id"]=="/books/OL9M"
    assert "not a calibrated probability" in row["score_method"]

def test_ambiguous_multilingual_metadata_is_preserved_without_pair_guessing():
    row=assess_edition_translation({
        "source_id":"/books/OL10M",
        "translation_of":"A title",
        "translated_from":["fre","ger"],
        "languages":["eng","urd"],
    })
    assert row["source_languages"]==["de","fr"]
    assert row["target_languages"]==["en","ur"]
    assert not any(item["evidence_type"]=="documented_language_pair" for item in row["evidence"])

def test_same_language_evidence_is_not_counted_as_a_language_change():
    rows=[
        Evidence(evidence_type=EvidenceType.DOCUMENTED_LANGUAGE_PAIR,source="catalog",source_id="record:1"),
        Evidence(evidence_type=EvidenceType.LANGUAGE_CHANGE,source="catalog",source_id="record:1"),
    ]
    r=classify_translation(rows,"English","en")
    assert r.confidence==0 and "do not show a language change" in r.rationale

def test_translation_can_coexist_with_abridgement():
    rows=[
        Evidence(evidence_type=EvidenceType.EXPLICIT_TRANSLATION,source="source A",source_id="1"),
        Evidence(evidence_type=EvidenceType.ABRIDGEMENT,source="source B",source_id="2"),
    ]
    r=classify_translation(rows,"fr","en")
    assert r.label=="possible_translation" and r.coexisting_relationships==["abridgement"]

def test_graph_does_not_infer_edges_from_work_nodes(tmp_path):
    path=tmp_path/"works.jsonl"
    path.write_text(json.dumps({"source_id":"/works/OL1W","title":"Work","source":"openlibrary"})+"\n")
    graph=build_graph(path)
    assert graph["nodes"]==1 and graph["edges"]==0

# These tests exercise seed safety without making any network requests.
def test_seed_normalization_is_accent_and_case_insensitive():
    import importlib.util
    script=Path(__file__).resolve().parents[2]/"scripts"/"ingest_starter.py"
    spec=importlib.util.spec_from_file_location("ingest_starter",script); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    assert module.norm("Les Misérables") == module.norm("LES MISERABLES")
    assert module.norm("Crime and Punishment") != module.norm("Crime and Punishment Notes")

def test_edition_records_preserve_translation_fields_without_inference(tmp_path):
    import json
    from literary_lineage.pipeline import normalize_snapshot
    src=tmp_path/"source"; src.mkdir()
    work={"key":"/works/OL1W","title":"Source Work","authors":[]}
    edition={"key":"/books/OL2M","title":"Source Work in English","languages":[{"key":"/languages/eng"}],"contributions":[{"name":"A Translator","role":"Translator"}],"translation_of":{"key":"/books/OL3M"}}
    (src/"OL1W.json").write_text(json.dumps(work));(src/"OL2M.json").write_text(json.dumps(edition))
    (src/"manifest.json").write_text(json.dumps({"records":[{"kind":"work","key":"/works/OL1W"},{"kind":"edition","key":"/books/OL2M","work_key":"/works/OL1W"}]}))
    result=normalize_snapshot(src,tmp_path/"out"/"works.jsonl")
    row=json.loads((tmp_path/"out"/"editions.jsonl").read_text())
    assert result["edition_records"]==1 and result["translation_links_inferred"]==0
    assert row["languages"]==["en"] and row["translation_of"]=={"key":"/books/OL3M"}
    assert row["contributions"][0]["role"]=="Translator"
    assert row["translation_assessment"]["label"]=="unclassified_version"

def test_graph_represents_openlibrary_translation_field_as_review_candidate(tmp_path):
    works=tmp_path/"works.jsonl"; editions=tmp_path/"editions.jsonl"
    works.write_text(json.dumps({"source_id":"/works/OL1W","title":"The Stranger","source":"openlibrary"})+"\n")
    editions.write_text(json.dumps({"source_id":"/books/OL2M","work_source_id":"/works/OL3W","title":"Nieznajomy","translation_of":"The Stranger","source_url":"https://openlibrary.org/books/OL2M"})+"\n")
    graph=build_graph(works,editions_path=editions)
    assert graph["translation_candidates"]==1
    assert graph["confirmed_translation_edges"]==0

def test_graph_does_not_emit_self_or_ambiguous_title_candidates(tmp_path):
    works=tmp_path/"works.jsonl"; editions=tmp_path/"editions.jsonl"
    works.write_text("\n".join(json.dumps(row) for row in [
        {"source_id":"/works/OL1W","title":"The Stranger"},
        {"source_id":"/works/OL2W","title":"The Stranger"},
    ])+"\n")
    editions.write_text("\n".join(json.dumps(row) for row in [
        {"source_id":"/books/OL1M","work_source_id":"/works/OL1W","translation_of":"The Stranger"},
        {"source_id":"/books/OL2M","work_source_id":"/works/OL3W","translation_of":"The Stranger"},
    ])+"\n")
    graph=build_graph(works,editions_path=editions)
    assert graph["translation_candidates"]==0
    assert graph["catalog_work_associations"]==1
    assert graph["confirmed_translation_edges"]==0

def test_iso639_three_letter_codes_normalize_to_common_two_letter_codes():
    assert normalize_language("pol") == "pl"
    assert normalize_language("nld") == "nl"
    assert normalize_language("zho") == "zh"

def test_translator_credit_extraction_requires_source_support(tmp_path):
    import json
    from literary_lineage.pipeline import normalize_snapshot
    src=tmp_path/"source";src.mkdir()
    (src/"OL1W.json").write_text(json.dumps({"key":"/works/OL1W","title":"Original"}))
    ed={"key":"/books/OL2M","title":"Version","contributions":["Ada Translator","Sam Editor"],"by_statement":"Translated by Ada Translator"}
    (src/"OL2M.json").write_text(json.dumps(ed));(src/"manifest.json").write_text(json.dumps({"records":[{"kind":"work","key":"/works/OL1W"},{"kind":"edition","key":"/books/OL2M","work_key":"/works/OL1W"}]}))
    normalize_snapshot(src,tmp_path/"out"/"works.jsonl")
    row=json.loads((tmp_path/"out"/"editions.jsonl").read_text())
    assert [x["name_as_recorded"] for x in row["translator_credit_candidates"]]==["Ada Translator"]
    assert row["translator_credit_candidates"][0]["confidence_category"]=="source_attributed_candidate"

def test_credit_extraction_matches_inverted_catalog_name_order(tmp_path):
    import json
    from literary_lineage.pipeline import normalize_snapshot
    src=tmp_path/"source";src.mkdir();(src/"OL1W.json").write_text(json.dumps({"key":"/works/OL1W","title":"Work"}))
    editions=[
      {"key":"/books/OL2M","title":"De vreemde","by_statement":"Harlan Coben ; vertaling [uit het Engels]: Martin Jansen in de Wal","contributions":["Jansen in de Wal, Martin"]},
      {"key":"/books/OL3M","title":"El juicio","by_statement":"James Patterson ; traducción, Sonia Verjosvki Paul","contributions":["Verjovsky Paul, Sonia, translation"]},
      {"key":"/books/OL4M","title":"ordinary edition","by_statement":"James Patterson with Maxine Paetro","contributions":["Paetro, Maxine, author"]},
    ]
    entries=[{"kind":"work","key":"/works/OL1W"}]
    for e in editions:
      (src/(e["key"].split('/')[-1]+".json")).write_text(json.dumps(e));entries.append({"kind":"edition","key":e["key"],"work_key":"/works/OL1W"})
    (src/"manifest.json").write_text(json.dumps({"records":entries}));normalize_snapshot(src,tmp_path/"out"/"works.jsonl")
    rows=list(map(json.loads,(tmp_path/"out"/"editions.jsonl").read_text().splitlines()))
    assert rows[0]["translator_credit_candidates"][0]["name_as_recorded"]=="Jansen in de Wal, Martin"
    assert rows[1]["translator_credit_candidates"][0]["name_as_recorded"]=="Verjovsky Paul, Sonia"
    assert rows[2]["translator_credit_candidates"]==[]

def test_credit_extraction_does_not_match_short_pinyin_inside_unrelated_words(tmp_path):
    import json
    from literary_lineage.pipeline import normalize_snapshot
    src=tmp_path/"source";src.mkdir();(src/"OL1W.json").write_text(json.dumps({"key":"/works/OL1W","title":"Work"}))
    edition={"key":"/books/OL2M","title":"Edition","contributions":["Ada"],"by_statement":"Ada is trying to publish this edition"}
    (src/"OL2M.json").write_text(json.dumps(edition));(src/"manifest.json").write_text(json.dumps({"records":[{"kind":"work","key":"/works/OL1W"},{"kind":"edition","key":"/books/OL2M","work_key":"/works/OL1W"}]}))
    normalize_snapshot(src,tmp_path/"out"/"works.jsonl")
    row=json.loads((tmp_path/"out"/"editions.jsonl").read_text())
    assert row["translator_credit_candidates"]==[]

def test_wikidata_query_returns_open_library_ids_and_resumes_by_query_version(tmp_path,monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from literary_lineage import wikidata
    works=tmp_path/"works.jsonl"
    works.write_text(json.dumps({"source_id":"/works/OL1W","title":"Fixture Work"})+"\n")
    output=tmp_path/"wikidata"
    query_payload=json.dumps({"results":{"bindings":[{"olid":{"type":"literal","value":"OL1W"},"work":{"type":"uri","value":"https://www.wikidata.org/entity/Q1"},"version":{"type":"uri","value":"https://www.wikidata.org/entity/Q2"},"translator":{"type":"uri","value":"https://www.wikidata.org/entity/Q3"}}]}}).encode()
    full_entity={"id":"Q2","lastrevid":123456,"claims":{"P629":[{"rank":"normal","mainsnak":{"property":"P629"},"qualifiers":{"P655":[{"datavalue":{"value":{"id":"Q3"}}}]},"references":[{"snaks":{"P854":[{"datavalue":{"value":"https://example.org/catalogue"}}]}}]}]}}
    entity_payload=json.dumps({"entities":{"Q1":{"id":"Q1","lastrevid":1,"claims":{}},"Q2":full_entity,"Q3":{"id":"Q3","lastrevid":3,"claims":{}}}}).encode()
    seen=[]
    class Response:
        headers={}
        def __init__(self,payload): self.payload=payload
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def read(self,limit): return self.payload[:limit]
    def fake_open(request,timeout):
        seen.append(request.full_url)
        return Response(entity_payload if "w/api.php?" in request.full_url else query_payload)
    monkeypatch.setattr(wikidata.urllib.request,"urlopen",fake_open)
    monkeypatch.setattr(wikidata.time,"sleep",lambda _:None)
    first=wikidata.extract(works,output,batch_size=10,pause=0,max_bytes=1_000_000)
    assert first["completed_batches"]==1 and first["rows_fetched_this_run"]==1
    assert first["entity_batches_fetched_this_run"]==1 and first["entities_fetched_this_run"]==3
    item=json.loads(next(output.glob("batch-*.json")).read_text())
    assert item["query_version"]==wikidata.QUERY_VERSION
    assert item["results"][0]["olid"]["value"]=="OL1W"
    assert item["data_sha256"]==wikidata._canonical_sha256(item["results"])
    assert "SELECT ?olid" in parse_qs(urlparse(seen[0]).query)["query"][0]
    stored=json.loads(next(output.glob("entities-*.json")).read_text())
    assert stored["data_sha256"]==wikidata._canonical_sha256(stored["entities"])
    retrieved=next(entity for entity in stored["entities"] if entity["id"]=="Q2")
    assert retrieved["lastrevid"]==123456
    assert retrieved["claims"]["P629"][0]["rank"]=="normal"
    assert "qualifiers" in retrieved["claims"]["P629"][0] and "references" in retrieved["claims"]["P629"][0]
    monkeypatch.setattr(wikidata.urllib.request,"urlopen",lambda *args,**kwargs: (_ for _ in ()).throw(AssertionError("completed batch should resume without another request")))
    second=wikidata.extract(works,output,batch_size=10,pause=0,max_bytes=1_000_000)
    assert second["completed_batches"]==1 and second["rows_fetched_this_run"]==0 and second["entities_fetched_this_run"]==0

def test_wikidata_retries_rate_limit_with_retry_after_and_bounded_response(monkeypatch):
    from email.message import Message
    from literary_lineage import wikidata
    attempts=[]; delays=[]
    headers=Message(); headers["Retry-After"]="3"
    class Response:
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def read(self,limit): return b'{"ok":true}'
    def fake_open(request,timeout):
        attempts.append(request.full_url)
        if len(attempts)==1: raise wikidata.urllib.error.HTTPError(request.full_url,429,"rate limited",headers,None)
        return Response()
    monkeypatch.setattr(wikidata.urllib.request,"urlopen",fake_open)
    monkeypatch.setattr(wikidata.time,"sleep",delays.append)
    payload=wikidata._open_with_retry(wikidata.urllib.request.Request("https://example.org"),100,1.2)
    assert payload==b'{"ok":true}' and len(attempts)==2
    assert delays==[3.0]

def test_wikidata_defers_retry_when_server_requests_a_long_cooldown(monkeypatch):
    from email.message import Message
    from literary_lineage import wikidata
    attempts=[]; delays=[]
    headers=Message(); headers["Retry-After"]="1000"
    def fake_open(request,timeout):
        attempts.append(request.full_url)
        raise wikidata.urllib.error.HTTPError(request.full_url,429,"rate limited",headers,None)
    monkeypatch.setattr(wikidata.urllib.request,"urlopen",fake_open)
    monkeypatch.setattr(wikidata.time,"sleep",delays.append)
    try:
        wikidata._open_with_retry(wikidata.urllib.request.Request("https://example.org"),100,1.2)
    except wikidata.urllib.error.HTTPError as error:
        assert error.code==429
    else:
        raise AssertionError("long server cooldown should defer the batch")
    assert len(attempts)==1 and delays==[]

def test_wikidata_identifier_filter_rejects_untrusted_query_values(tmp_path,monkeypatch):
    from literary_lineage import wikidata
    works=tmp_path/"works.jsonl"
    works.write_text("\n".join(json.dumps({"source_id":value}) for value in ["/works/OL1W","/works/OL2W\" } UNION { ?s ?p ?o"])+"\n")
    monkeypatch.setattr(wikidata.urllib.request,"urlopen",lambda *args,**kwargs: (_ for _ in ()).throw(AssertionError("no request expected")))
    result=wikidata.extract(works,tmp_path/"wikidata",pause=0)
    assert result["candidate_ids"]==1 and result["completed_batches"]==0
