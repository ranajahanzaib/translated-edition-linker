import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.matching import (
    MatchDecision,
    deterministic_match,
    run_entity_matching,
    write_match_decisions,
)


def test_deterministic_match_enforces_granularity_and_matches_identifiers():
    work = {"entity_type": "work", "source_id": "/works/OL1W", "wikidata_qid": "Q1"}
    edition = {"entity_type": "edition", "source_id": "/books/OL1M", "wikidata_qid": "Q1", "isbn_13": ["978-0-14-044913-6"]}
    edition_b = {"entity_type": "edition", "source_id": "/books/OL2M", "isbn_13": ["9780140449136"]}

    assert deterministic_match(work, edition) is None
    assert deterministic_match(edition, edition_b)["matched_by"] == "validated_isbn"
    assert deterministic_match(work, {"entity_type": "work", "source_id": "wd:Q1", "wikidata_qid": "Q1"})["matched_by"] == "exact_wikidata_qid"


def test_run_entity_matching_and_persist_decisions(tmp_path):
    left = [
        {"entity_type": "work", "source_id": "/works/OL1W", "title": "The Stranger", "authors": ["Albert Camus"], "original_language": "fr", "first_publish_date": "1942"},
        {"entity_type": "work", "source_id": "/works/OL2W", "title": "The Trial", "authors": ["Franz Kafka"], "original_language": "de"},
    ]
    right = [
        {"entity_type": "work", "source_id": "wd:Q1", "title": "Stranger", "authors": ["Albert Camus"], "original_language": "fr", "first_publish_date": "1942"},
        {"entity_type": "work", "source_id": "wd:Q2", "title": "The Trial", "authors": ["Other Author"], "original_language": "de"},
    ]

    decisions = run_entity_matching(left, right)
    by_pair = {(d["left_id"], d["right_id"]): d for d in decisions}

    assert by_pair[("/works/OL1W", "wd:Q1")]["decision"] == MatchDecision.AUTOMATICALLY_ACCEPTED
    assert by_pair[("/works/OL1W", "wd:Q1")]["score"] >= 85
    assert "not a calibrated probability" in by_pair[("/works/OL1W", "wd:Q1")]["score_method"]
    assert by_pair[("/works/OL2W", "wd:Q2")]["decision"] == MatchDecision.CONFLICTING_EVIDENCE

    review_case = run_entity_matching(
        [{"entity_type": "work", "source_id": "/works/OL3W", "title": "The Metamorphosis", "original_language": "de"}],
        [{"entity_type": "work", "source_id": "wd:Q3", "title": "The Metamorphosis", "original_language": "de"}],
    )
    assert review_case[0]["decision"] == MatchDecision.AWAITING_REVIEW

    out = write_match_decisions(decisions, tmp_path / "decisions.jsonl")
    rows = [json.loads(line) for line in out.read_text().splitlines() if line.strip()]
    assert len(rows) == len(decisions)
