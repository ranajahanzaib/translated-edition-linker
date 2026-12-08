import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.attribution import (
    AttributionStatus,
    build_attribution_report,
    classify_edition_attribution,
)


def _edition(
    source_id: str,
    label: str = "probable_translation",
    confidence_category: str = "moderate",
    credits: list[dict] | None = None,
    **extra,
) -> dict:
    row = {
        "source_id": source_id,
        "work_source_id": "/works/OL1W",
        "source": "openlibrary",
        "publication_date": "1986",
        "publisher": "Penguin",
        "languages": ["en"],
        "translator_credit_candidates": credits or [],
        "translation_assessment": {
            "label": label,
            "confidence_category": confidence_category,
            "source_languages": ["fr"],
            "target_languages": ["en"],
        },
    }
    row.update(extra)
    return row


def test_classify_edition_attribution_covers_all_statuses():
    assert (
        classify_edition_attribution(_edition("/books/OL1M", label="ordinary_edition"))["status"]
        == AttributionStatus.NOT_APPLICABLE
    )
    assert (
        classify_edition_attribution(
            _edition("/books/OL2M", credits=[{"name_as_recorded": "Ada Translator", "person_id": "p1"}])
        )["status"]
        == AttributionStatus.RECORDED
    )
    assert (
        classify_edition_attribution(_edition("/books/OL3M"))["status"]
        == AttributionStatus.MISSING
    )
    assert (
        classify_edition_attribution(
            _edition("/books/OL4M", credits=[{"name_as_recorded": "Anonymous"}])
        )["status"]
        == AttributionStatus.ANONYMOUS
    )
    assert (
        classify_edition_attribution(
            _edition(
                "/books/OL5M",
                credits=[{"name_as_recorded": "A. Translator", "identity_status": "unresolved"}],
            )
        )["status"]
        == AttributionStatus.UNRESOLVED
    )
    assert (
        classify_edition_attribution(
            _edition(
                "/books/OL6M",
                credits=[{"name_as_recorded": "Ada"}],
                conflicting_translator_credits=True,
            )
        )["status"]
        == AttributionStatus.CONFLICTING
    )
    assert (
        classify_edition_attribution(
            _edition("/books/OL7M", credits=[{"name_as_recorded": "Ada et al."}])
        )["status"]
        == AttributionStatus.PARTIAL_CO_TRANSLATOR
    )
    assert (
        classify_edition_attribution(
            _edition(
                "/books/OL8M",
                credits=[{"name_as_recorded": "Ada"}],
                cross_source_translator_credits=[],
            )
        )["status"]
        == AttributionStatus.CROSS_SOURCE_DISCREPANCY
    )


def test_build_attribution_report_computes_explicit_denominators_and_breakdowns(tmp_path):
    works = tmp_path / "works.jsonl"
    editions = tmp_path / "editions.jsonl"
    works.write_text(
        json.dumps({"source_id": "/works/OL1W", "title": "L'Etranger", "authors": [{"name": "Albert Camus"}]})
        + "\n"
    )
    rows = [
        _edition("/books/OL1M", credits=[{"name_as_recorded": "Stuart Gilbert", "person_id": "p1"}]),
        _edition("/books/OL2M"),
        _edition("/books/OL3M", label="ordinary_edition"),
    ]
    editions.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    report = build_attribution_report(editions, works)

    assert report["overall"]["numerator"] == 1
    assert report["overall"]["denominator"] == 2
    assert report["overall"]["coverage_percent"] == 50.0
    assert report["overall"]["total_records_inspected"] == 3
    assert report["status_counts"]["recorded"] == 1
    assert report["status_counts"]["missing"] == 1
    assert report["status_counts"]["not_applicable"] == 1

    for dimension in (
        "target_language",
        "source_language",
        "publication_decade",
        "publisher",
        "original_author",
        "source_dataset",
        "confidence_category",
    ):
        assert dimension in report["coverage_by"]
        assert report["coverage_by"][dimension]

    assert report["coverage_by"]["target_language"]["en"]["numerator"] == 1
    assert report["coverage_by"]["target_language"]["en"]["denominator"] == 2
    assert report["coverage_by"]["publication_decade"]["1980s"]["coverage_percent"] == 50.0
    assert report["coverage_by"]["original_author"]["Albert Camus"]["denominator"] == 2
