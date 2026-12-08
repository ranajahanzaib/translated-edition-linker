import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.expressions import (
    OriginalExpressionOutcome,
    build_translation_chains,
    identify_original_expression,
)


def test_identify_original_expression_outcomes():
    work = {"source_id": "/works/OL1W", "original_language": "fr"}
    editions = [
        {"source_id": "/books/OL1M", "translated_from": ["fre"], "languages": ["eng"], "publication_date": "1946"},
        {"source_id": "/books/OL2M", "languages": ["fre"], "publication_date": "1942"},
    ]
    supported = identify_original_expression(work, editions, wikidata_context={"work_qid": "Q1", "original_language": "fr"})
    assert supported["outcome"] == OriginalExpressionOutcome.SUPPORTED
    assert supported["selected_language"] == "fr"
    assert supported["earliest_recorded_edition_year"] == 1942

    probable = identify_original_expression({"source_id": "/works/OL2W", "original_language": "de"}, [])
    assert probable["outcome"] == OriginalExpressionOutcome.PROBABLE
    assert probable["selected_language"] == "de"

    competing = identify_original_expression(
        {"source_id": "/works/OL3W", "original_language": "fr"},
        [],
        wikidata_context={"work_qid": "Q3", "original_language": "en"},
    )
    assert competing["outcome"] == OriginalExpressionOutcome.COMPETING
    assert competing["selected_language"] is None

    unresolved = identify_original_expression(
        {"source_id": "/works/OL4W"},
        [{"source_id": "/books/OL9M", "languages": ["eng"], "publication_date": "1950"}],
    )
    assert unresolved["outcome"] == OriginalExpressionOutcome.UNRESOLVED
    assert unresolved["selected_language"] is None


def test_build_translation_chains_tracks_indirect_paths_without_inferring_direct_link():
    editions = [
        {"source_id": "/books/OL1M", "translated_from": ["fre"], "languages": ["eng"]},
        {"source_id": "/books/OL2M", "translated_from": ["eng"], "languages": ["urd"]},
    ]
    result = build_translation_chains(editions, original_work_language="fr")

    assert result["original_work_language"] == "fr"
    paths = {tuple(c["path"]): c for c in result["chains"]}
    assert ("fr", "en") in paths
    assert paths[("fr", "en")]["is_indirect"] is False
    assert ("fr", "en", "ur") in paths
    assert paths[("fr", "en", "ur")]["is_indirect"] is True
    assert paths[("fr", "en", "ur")]["intermediate_languages"] == ["en"]
    assert ("fr", "ur") not in paths
