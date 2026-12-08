"""Evidence-driven original-expression identification and indirect translation chain tracking."""
from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from .core import normalize_language, normalize_title


class OriginalExpressionOutcome(StrEnum):
    SUPPORTED = "supported"
    PROBABLE = "probable"
    COMPETING = "competing"
    UNRESOLVED = "unresolved"


def _extract_year(value: Any) -> int | None:
    if isinstance(value, int) and 500 <= value <= 2100:
        return value
    if isinstance(value, str):
        match = re.search(r"\b(1[0-9]{3}|20[0-9]{2}|2100|[5-9][0-9]{2})\b", value)
        return int(match.group(1)) if match else None
    return None


def _lang_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        raw = [raw] if raw is not None else []
    out: list[str] = []
    for item in raw:
        val = item.get("key", "").rsplit("/", 1)[-1] if isinstance(item, dict) else item
        code = normalize_language(val if isinstance(val, str) else None)
        if code:
            out.append(code)
    return sorted(set(out))


def identify_original_expression(
    work: dict[str, Any],
    editions: list[dict[str, Any]],
    wikidata_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Identify candidate original expressions for a work without conflating earliest edition with original."""
    candidates: dict[str, dict[str, Any]] = {}

    def _add_support(lang: str, source: str, weight: int, detail: str) -> None:
        entry = candidates.setdefault(
            lang,
            {
                "language": lang,
                "score": 0,
                "independent_sources": set(),
                "evidence": [],
            },
        )
        entry["independent_sources"].add(source)
        entry["score"] += weight
        entry["evidence"].append({"source": source, "detail": detail})

    # 1. Explicit work-level original language
    work_orig_lang = normalize_language(work.get("original_language"))
    if work_orig_lang:
        _add_support(work_orig_lang, "openlibrary_work", 45, f"work.original_language={work_orig_lang}")

    # 2. Wikidata work-level language
    if isinstance(wikidata_context, dict):
        wd_lang = normalize_language(wikidata_context.get("original_language"))
        if wd_lang:
            _add_support(wd_lang, f"wikidata:{wikidata_context.get('work_qid', 'work')}", 45, f"wikidata.original_language={wd_lang}")

    # 3. Edition translated_from declarations (only when single unambiguous source language)
    for ed in editions:
        src_langs = _lang_list(ed.get("translated_from"))
        if len(src_langs) == 1:
            _add_support(
                src_langs[0],
                f"edition:{ed.get('source_id', '')}",
                25,
                f"edition translated_from={src_langs[0]}",
            )

    # 4. Chronology as supporting evidence only (never proof)
    dated_editions = [
        (y, ed)
        for ed in editions
        if (y := _extract_year(ed.get("publication_date"))) is not None
    ]
    earliest_year = min((y for y, _ in dated_editions), default=None)

    ranked = sorted(
        (
            {
                "language": c["language"],
                "score": min(100, c["score"]),
                "independent_source_count": len(c["independent_sources"]),
                "evidence": c["evidence"],
            }
            for c in candidates.values()
        ),
        key=lambda x: (-x["score"], -x["independent_source_count"], x["language"]),
    )

    if not ranked:
        outcome = OriginalExpressionOutcome.UNRESOLVED
        rationale = "No documented original-language or translated_from evidence; chronology alone is insufficient."
    elif len(ranked) >= 2 and ranked[0]["score"] - ranked[1]["score"] <= 15:
        outcome = OriginalExpressionOutcome.COMPETING
        rationale = "Multiple candidate original expressions have comparable supporting evidence."
    elif ranked[0]["score"] >= 70 and ranked[0]["independent_source_count"] >= 2:
        outcome = OriginalExpressionOutcome.SUPPORTED
        rationale = "Multiple independent sources support a single original expression."
    elif ranked[0]["score"] >= 40:
        outcome = OriginalExpressionOutcome.PROBABLE
        rationale = "Available evidence points to a probable original expression, pending independent corroboration."
    else:
        outcome = OriginalExpressionOutcome.UNRESOLVED
        rationale = "Evidence is below the threshold for a probable original expression."

    return {
        "work_id": work.get("source_id"),
        "outcome": outcome.value,
        "selected_language": ranked[0]["language"] if outcome in {OriginalExpressionOutcome.SUPPORTED, OriginalExpressionOutcome.PROBABLE} else None,
        "candidates": ranked,
        "earliest_recorded_edition_year": earliest_year,
        "rationale": rationale,
    }


def build_translation_chains(
    editions: list[dict[str, Any]],
    original_work_language: str | None = None,
) -> dict[str, Any]:
    """Build documented direct and indirect translation chains without inferring skipped steps."""
    orig_lang = normalize_language(original_work_language)
    expressions_by_pair: dict[tuple[str, str], dict[str, Any]] = {}

    for ed in editions:
        src_langs = _lang_list(ed.get("translated_from"))
        tgt_langs = _lang_list(ed.get("languages"))
        if len(src_langs) != 1 or len(tgt_langs) != 1:
            continue
        src, tgt = src_langs[0], tgt_langs[0]
        if src == tgt:
            continue
        pair = (src, tgt)
        expr = expressions_by_pair.setdefault(
            pair,
            {
                "immediate_source_language": src,
                "target_language": tgt,
                "original_work_language": orig_lang,
                "edition_ids": [],
                "is_indirect": bool(orig_lang and src != orig_lang),
            },
        )
        if ed.get("source_id"):
            expr["edition_ids"].append(ed["source_id"])

    # Reconstruct multi-hop paths from documented (src -> tgt) edges
    adj: dict[str, list[str]] = {}
    for src, tgt in sorted(expressions_by_pair):
        adj.setdefault(src, []).append(tgt)

    chains: list[dict[str, Any]] = []
    if orig_lang and orig_lang in adj:
        queue: list[list[str]] = [[orig_lang]]
        while queue:
            path = queue.pop(0)
            last = path[-1]
            if len(path) >= 2:
                chains.append(
                    {
                        "path": path,
                        "is_indirect": len(path) > 2,
                        "intermediate_languages": path[1:-1],
                        "target_language": last,
                    }
                )
            for nxt in adj.get(last, []):
                if nxt not in path:
                    queue.append([*path, nxt])

    return {
        "original_work_language": orig_lang,
        "documented_language_pairs": list(expressions_by_pair.values()),
        "chains": chains,
        "note": "Indirect translation chains reflect only documented immediate source-to-target links; direct translation from an earlier language is never inferred.",
    }
