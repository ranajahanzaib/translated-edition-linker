import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.core import assess_edition_translation
from literary_lineage.pipeline import normalize_snapshot
from literary_lineage.wikidata import load_wikidata_index


def _write_wikidata_fixture(wd_dir: Path, translator_label: str = "Stuart Gilbert", rank: str = "http://wikiba.se/ontology#NormalRank") -> None:
    wd_dir.mkdir(parents=True, exist_ok=True)
    batch = {
        "batch": ["OL1W"],
        "results": [
            {
                "olid": {"type": "literal", "value": "OL1W"},
                "work": {"type": "uri", "value": "https://www.wikidata.org/entity/Q100"},
                "version": {"type": "uri", "value": "https://www.wikidata.org/entity/Q200"},
                "translator": {"type": "uri", "value": "https://www.wikidata.org/entity/Q300"},
                "translatorLabel": {"type": "literal", "value": translator_label},
                "languageLabel": {"type": "literal", "value": "English"},
                "rank": {"type": "uri", "value": rank},
                "reference": {"type": "uri", "value": "https://example.org/ref"},
            }
        ],
    }
    entities = {
        "entity_version": "wikidata-selected-entities-v1",
        "entities": [
            {"id": "Q100", "lastrevid": 111},
            {"id": "Q200", "lastrevid": 222},
        ],
    }
    (wd_dir / "batch-test.json").write_text(json.dumps(batch))
    (wd_dir / "entities-test.json").write_text(json.dumps(entities))


def test_load_wikidata_index_and_corroborate_translation(tmp_path):
    wd_dir = tmp_path / "wikidata"
    _write_wikidata_fixture(wd_dir)

    index = load_wikidata_index(wd_dir)
    assert "/works/OL1W" in index
    assert index["/works/OL1W"]["work_qid"] == "Q100"
    assert index["/works/OL1W"]["lastrevid"] == 111
    assert index["/works/OL1W"]["statements"][0]["version_lastrevid"] == 222

    edition = {
        "source_id": "/books/OL9M",
        "translation_of": "L'Etranger",
        "translated_from": [{"key": "/languages/fre"}],
        "languages": [{"key": "/languages/eng"}],
        "translator_credit_candidates": [{"name_as_recorded": "Stuart Gilbert"}],
    }
    result = assess_edition_translation(edition, wikidata_context=index["/works/OL1W"])
    assert result["independent_support_groups"] == 2
    assert result["confidence"] >= 55
    assert "wikidata_statements" in result


def test_wikidata_contradictory_translator_flags_unresolved(tmp_path):
    wd_dir = tmp_path / "wikidata"
    _write_wikidata_fixture(wd_dir, translator_label="Matthew Ward")
    index = load_wikidata_index(wd_dir)

    edition = {
        "source_id": "/books/OL9M",
        "translation_of": "L'Etranger",
        "translated_from": [{"key": "/languages/fre"}],
        "languages": [{"key": "/languages/eng"}],
        "translator_credit_candidates": [{"name_as_recorded": "Stuart Gilbert"}],
    }
    result = assess_edition_translation(edition, wikidata_context=index["/works/OL1W"])
    assert result["label"] == "unresolved"
    assert len(result["contradictory_evidence"]) == 1


def test_wikidata_deprecated_rank_is_ignored_and_pipeline_attaches_qid(tmp_path):
    wd_dir = tmp_path / "wikidata"
    _write_wikidata_fixture(wd_dir, rank="http://wikiba.se/ontology#DeprecatedRank")

    src = tmp_path / "source"
    src.mkdir()
    (src / "OL1W.json").write_text(json.dumps({"key": "/works/OL1W", "title": "L'Etranger"}))
    (src / "OL2M.json").write_text(
        json.dumps(
            {
                "key": "/books/OL2M",
                "title": "The Stranger",
                "languages": [{"key": "/languages/eng"}],
                "translation_of": "L'Etranger",
            }
        )
    )
    (src / "manifest.json").write_text(
        json.dumps(
            {
                "records": [
                    {"kind": "work", "key": "/works/OL1W"},
                    {"kind": "edition", "key": "/books/OL2M", "work_key": "/works/OL1W"},
                ]
            }
        )
    )

    out_works = tmp_path / "out" / "works.jsonl"
    normalize_snapshot(src, out_works, wikidata_dir=wd_dir)
    work_row = json.loads(out_works.read_text())
    edition_row = json.loads((tmp_path / "out" / "editions.jsonl").read_text())

    assert work_row["wikidata_qid"] == "Q100"
    assert "wikidata_statements" not in edition_row["translation_assessment"]
