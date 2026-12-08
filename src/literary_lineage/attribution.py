"""Detect missing or incomplete translator attribution and compute explicit-denominator coverage."""
from __future__ import annotations

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Any

from .core import normalize_language, normalize_title

_ELIGIBLE_TRANSLATION_LABELS = {
    "supported_translation",
    "probable_translation",
    "possible_translation",
}

_ANONYMOUS_MARKERS = {
    "anonymous",
    "anon",
    "unknown",
    "unattributed",
    "not stated",
    "translator unknown",
}

_PARTIAL_CO_TRANSLATOR_RE = re.compile(r"\b(et\s+al\.?|and\s+others)\b", re.I)


class AttributionStatus(StrEnum):
    RECORDED = "recorded"
    MISSING = "missing"
    ANONYMOUS = "anonymous"
    UNRESOLVED = "unresolved"
    CONFLICTING = "conflicting"
    PARTIAL_CO_TRANSLATOR = "partial_co_translator"
    CROSS_SOURCE_DISCREPANCY = "cross_source_discrepancy"
    NOT_APPLICABLE = "not_applicable"


def _extract_decade(value: Any) -> str:
    """Extract publication decade label (e.g., '1980s') without fabricating precision."""
    if isinstance(value, int) and 500 <= value <= 2100:
        return f"{(value // 10) * 10}s"
    if isinstance(value, str):
        match = re.search(r"\b(1[0-9]{3}|20[0-9]{2}|2100|[5-9][0-9]{2})\b", value)
        if match:
            year = int(match.group(1))
            return f"{(year // 10) * 10}s"
    return "unknown"


def _is_usable_status(status: AttributionStatus) -> bool:
    """Return True when the record has usable translator metadata for coverage."""
    return status in {
        AttributionStatus.RECORDED,
        AttributionStatus.UNRESOLVED,
        AttributionStatus.PARTIAL_CO_TRANSLATOR,
    }


def classify_edition_attribution(edition: dict[str, Any]) -> dict[str, Any]:
    """Classify translator attribution status for a single normalized edition record."""
    assessment = edition.get("translation_assessment") or {}
    label = str(assessment.get("label") or "unclassified_version")
    confidence_category = str(assessment.get("confidence_category") or "insufficient")
    source_id = str(edition.get("source_id") or "")

    if label not in _ELIGIBLE_TRANSLATION_LABELS:
        return {
            "source_id": source_id,
            "status": AttributionStatus.NOT_APPLICABLE.value,
            "terminology": "not_applicable",
            "eligible": False,
            "usable_translator_metadata": False,
            "confidence_category": confidence_category,
            "reasons": ["Record is not classified as an eligible translation."],
        }

    credits = edition.get("translator_credit_candidates") or []
    cross_source_credits = edition.get("cross_source_translator_credits") or []
    names = [
        str(c.get("name_as_recorded") or "").strip()
        for c in credits
        if isinstance(c, dict) and str(c.get("name_as_recorded") or "").strip()
    ]
    cross_names = [
        str(c.get("name_as_recorded") or "").strip()
        for c in cross_source_credits
        if isinstance(c, dict) and str(c.get("name_as_recorded") or "").strip()
    ]

    # Check cross-source discrepancy: present in one source, absent in another
    if (bool(names) != bool(cross_names)) and (
        "cross_source_translator_credits" in edition
    ):
        return {
            "source_id": source_id,
            "status": AttributionStatus.CROSS_SOURCE_DISCREPANCY.value,
            "terminology": "cross_source_attribution_discrepancy",
            "eligible": True,
            "usable_translator_metadata": bool(names or cross_names),
            "confidence_category": confidence_category,
            "reasons": ["Translator credit is present in one source but missing from another."],
        }

    all_names = names + [n for n in cross_names if n not in names]
    if not all_names:
        return {
            "source_id": source_id,
            "status": AttributionStatus.MISSING.value,
            "terminology": "translator_metadata_gap",
            "eligible": True,
            "usable_translator_metadata": False,
            "confidence_category": confidence_category,
            "reasons": ["Eligible translation record has no recorded translator metadata."],
        }

    normalized_names = {normalize_title(n) for n in all_names}
    if normalized_names & _ANONYMOUS_MARKERS:
        return {
            "source_id": source_id,
            "status": AttributionStatus.ANONYMOUS.value,
            "terminology": "missing_catalog_attribution",
            "eligible": True,
            "usable_translator_metadata": False,
            "confidence_category": confidence_category,
            "reasons": ["Translator is explicitly described as anonymous or unknown."],
        }

    if edition.get("conflicting_translator_credits") or (
        names and cross_names and {normalize_title(n) for n in names} != {normalize_title(n) for n in cross_names}
    ):
        return {
            "source_id": source_id,
            "status": AttributionStatus.CONFLICTING.value,
            "terminology": "cross_source_attribution_discrepancy",
            "eligible": True,
            "usable_translator_metadata": False,
            "confidence_category": confidence_category,
            "reasons": ["Conflicting translator credits recorded across sources or statements."],
        }

    if edition.get("partial_co_translator") or any(
        _PARTIAL_CO_TRANSLATOR_RE.search(n) for n in all_names
    ):
        return {
            "source_id": source_id,
            "status": AttributionStatus.PARTIAL_CO_TRANSLATOR.value,
            "terminology": "partial_co_translator_attribution",
            "eligible": True,
            "usable_translator_metadata": True,
            "confidence_category": confidence_category,
            "reasons": ["Co-translator attribution appears partial or truncated."],
        }

    has_unresolved_identity = any(
        isinstance(c, dict)
        and (c.get("identity_status") == "unresolved" or not (c.get("person_id") or c.get("qid")))
        for c in credits
    )
    if has_unresolved_identity and any(
        isinstance(c, dict) and c.get("identity_status") == "unresolved" for c in credits
    ):
        return {
            "source_id": source_id,
            "status": AttributionStatus.UNRESOLVED.value,
            "terminology": "unresolved_translator_identity",
            "eligible": True,
            "usable_translator_metadata": True,
            "confidence_category": confidence_category,
            "reasons": ["Translator name is recorded, but person identity remains unresolved."],
        }

    return {
        "source_id": source_id,
        "status": AttributionStatus.RECORDED.value,
        "terminology": "recorded_translator_attribution",
        "eligible": True,
        "usable_translator_metadata": True,
        "confidence_category": confidence_category,
        "reasons": ["Eligible translation record has recorded translator metadata."],
    }


def _bucket_coverage(rows: list[dict[str, Any]], key_fn: Any) -> dict[str, dict[str, Any]]:
    """Aggregate explicit numerator/denominator coverage for a grouping key."""
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        if not row["eligible"]:
            continue
        keys = key_fn(row)
        if not keys:
            keys = ["unknown"]
        for k in keys:
            entry = buckets.setdefault(k, {"numerator": 0, "denominator": 0})
            entry["denominator"] += 1
            if row["usable_translator_metadata"]:
                entry["numerator"] += 1
    out: dict[str, dict[str, Any]] = {}
    for k in sorted(buckets):
        num = buckets[k]["numerator"]
        den = buckets[k]["denominator"]
        ratio = round(num / den, 6) if den > 0 else None
        out[k] = {
            "numerator": num,
            "denominator": den,
            "coverage_ratio": ratio,
            "coverage_percent": round(ratio * 100, 2) if ratio is not None else None,
        }
    return out


def build_attribution_report(
    editions_path: Path,
    works_path: Path | None = None,
) -> dict[str, Any]:
    """Compute attribution gap classifications and explicit-denominator coverage breakdowns."""
    work_authors: dict[str, list[str]] = {}
    if works_path is not None and works_path.exists():
        for line in works_path.read_text().splitlines():
            if not line.strip():
                continue
            w = json.loads(line)
            wid = w.get("source_id")
            if wid:
                authors = [
                    str(a.get("name") or a.get("key") or a)
                    for a in (w.get("authors") or [])
                ]
                work_authors[wid] = authors or ["unknown"]

    records: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {s.value: 0 for s in AttributionStatus}

    if editions_path.exists():
        for line in editions_path.read_text().splitlines():
            if not line.strip():
                continue
            edition = json.loads(line)
            classified = classify_edition_attribution(edition)
            status_counts[classified["status"]] += 1

            assessment = edition.get("translation_assessment") or {}
            src_langs = [
                c
                for c in (
                    normalize_language(x) for x in (assessment.get("source_languages") or [])
                )
                if c
            ]
            tgt_langs = [
                c
                for c in (
                    normalize_language(x)
                    for x in (assessment.get("target_languages") or edition.get("languages") or [])
                )
                if c
            ]
            classified["_meta"] = {
                "target_languages": sorted(set(tgt_langs)) or ["unknown"],
                "source_languages": sorted(set(src_langs)) or ["unknown"],
                "publication_decade": [_extract_decade(edition.get("publication_date"))],
                "publisher": [str(edition.get("publisher") or "unknown")],
                "original_author": work_authors.get(
                    str(edition.get("work_source_id") or ""), ["unknown"]
                ),
                "source_dataset": [str(edition.get("source") or "unknown")],
                "confidence_category": [classified["confidence_category"]],
            }
            records.append(classified)

    eligible_rows = [r for r in records if r["eligible"]]
    numerator = sum(1 for r in eligible_rows if r["usable_translator_metadata"])
    denominator = len(eligible_rows)
    ratio = round(numerator / denominator, 6) if denominator > 0 else None

    return {
        "definition": "translations_with_usable_translator_metadata / eligible_translation_records",
        "overall": {
            "numerator": numerator,
            "denominator": denominator,
            "coverage_ratio": ratio,
            "coverage_percent": round(ratio * 100, 2) if ratio is not None else None,
            "total_records_inspected": len(records),
        },
        "status_counts": status_counts,
        "coverage_by": {
            "target_language": _bucket_coverage(records, lambda r: r["_meta"]["target_languages"]),
            "source_language": _bucket_coverage(records, lambda r: r["_meta"]["source_languages"]),
            "publication_decade": _bucket_coverage(records, lambda r: r["_meta"]["publication_decade"]),
            "publisher": _bucket_coverage(records, lambda r: r["_meta"]["publisher"]),
            "original_author": _bucket_coverage(records, lambda r: r["_meta"]["original_author"]),
            "source_dataset": _bucket_coverage(records, lambda r: r["_meta"]["source_dataset"]),
            "confidence_category": _bucket_coverage(records, lambda r: r["_meta"]["confidence_category"]),
        },
        "note": "Missing catalog attribution reflects incomplete metadata in indexed records, not a claim that a translator was denied credit.",
    }
