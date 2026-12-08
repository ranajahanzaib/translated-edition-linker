import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.translators import (
    ContributorRole,
    extract_translator_credits,
    resolve_translator_identities,
)


def test_extracts_notes_translation_statement_and_preserves_offsets():
    edition = {
        "source_id": "/books/OL1M",
        "notes": {"type": "/type/text", "value": "First edition. Translated by Stuart Gilbert."},
        "translation_statement": "Translation revised by Matthew Ward.",
    }
    res = extract_translator_credits(edition)
    names = {c["name_as_recorded"]: c for c in res["translator_credit_candidates"]}

    assert "Stuart Gilbert" in names
    assert names["Stuart Gilbert"]["role"] == ContributorRole.TRANSLATOR
    assert names["Stuart Gilbert"]["evidence"]["span"] == [14, 43]
    assert names["Stuart Gilbert"]["evidence"]["exact_text"] == " Translated by Stuart Gilbert"

    assert "Matthew Ward" in names
    assert names["Matthew Ward"]["role"] == ContributorRole.REVISING_TRANSLATOR
    assert names["Matthew Ward"]["evidence"]["field"] == "translation_statement"


def test_distinguishes_co_translators_and_excludes_non_translator_roles():
    edition = {
        "source_id": "/books/OL2M",
        "by_statement": "Translated by Richard Pevear and Larissa Volokhonsky.",
        "contributions": [
            {"name": "Jane Doe", "role": "Editor"},
            {"name": "John Roe", "role": "Adapter"},
            {"name": "Sam Poe", "role": "Annotator"},
        ],
    }
    res = extract_translator_credits(edition)
    translators = {c["name_as_recorded"]: c for c in res["translator_credit_candidates"]}
    others = {c["name_as_recorded"]: c for c in res["other_contributor_credits"]}

    assert translators["Richard Pevear"]["role"] == ContributorRole.CO_TRANSLATOR
    assert translators["Larissa Volokhonsky"]["role"] == ContributorRole.CO_TRANSLATOR
    assert set(others.keys()) == {"Jane Doe", "John Roe", "Sam Poe"}
    assert others["Jane Doe"]["role"] == ContributorRole.EDITOR


def test_extracts_multilingual_urdu_and_french_credits():
    edition = {
        "source_id": "/books/OL3M",
        "by_statement": "Traduit par Albert Camus",
        "notes": "ترجمہ: انتظار حسین",
    }
    res = extract_translator_credits(edition)
    names = [c["name_as_recorded"] for c in res["translator_credit_candidates"]]
    assert "Albert Camus" in names
    assert "انتظار حسین" in names


def test_resolves_translator_identity_via_wikidata_without_merging_by_name_alone():
    credits = [
        {"name_as_recorded": "Stuart Gilbert", "role": "translator"},
        {"name_as_recorded": "Unknown Name", "role": "translator"},
    ]
    wd_context = {
        "work_qid": "Q100",
        "statements": [
            {"translator_label": "Stuart Gilbert", "translator_qid": "Q300", "rank": "normal"}
        ],
    }
    resolved = resolve_translator_identities(credits, wikidata_context=wd_context)
    assert resolved[0]["identity_status"] == "resolved_via_wikidata"
    assert resolved[0]["qid"] == "Q300"
    assert resolved[1]["identity_status"] == "unresolved"
    assert "qid" not in resolved[1]
