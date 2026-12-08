"""Multi-stage cross-source entity matching (Stages A-E) for works, editions, and people."""
from __future__ import annotations

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from .core import normalize_language, normalize_title


class MatchDecision(StrEnum):
    AUTOMATICALLY_ACCEPTED = "automatically_accepted"
    AWAITING_REVIEW = "awaiting_review"
    CONFLICTING_EVIDENCE = "conflicting_evidence"
    REJECTED = "rejected"
    MANUALLY_ACCEPTED = "manually_accepted"
    MANUALLY_CORRECTED = "manually_corrected"


def _clean_isbn(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"[^0-9Xx]", "", value).upper()
    return cleaned if len(cleaned) in {10, 13} else None


def _entity_isbns(entity: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for field in ("isbn", "isbn_10", "isbn_13", "isbns"):
        raw = entity.get(field)
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            cleaned = _clean_isbn(item)
            if cleaned:
                out.add(cleaned)
    return out


def _extract_year(value: Any) -> int | None:
    if isinstance(value, int) and 500 <= value <= 2100:
        return value
    if isinstance(value, str):
        match = re.search(r"\b(1[0-9]{3}|20[0-9]{2}|2100|[5-9][0-9]{2})\b", value)
        return int(match.group(1)) if match else None
    return None


def deterministic_match(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any] | None:
    """Stage A: Deterministic matching with strict entity-granularity validation."""
    left_kind = str(left.get("entity_type") or left.get("kind") or "work")
    right_kind = str(right.get("entity_type") or right.get("kind") or "work")
    if left_kind != right_kind:
        return None

    left_olid = str(left.get("source_id") or "").strip()
    right_olid = str(right.get("source_id") or "").strip()
    if left_olid and left_olid == right_olid:
        return {"matched_by": "exact_openlibrary_id", "identifier": left_olid}

    left_qid = str(left.get("wikidata_qid") or left.get("qid") or "").strip()
    right_qid = str(right.get("wikidata_qid") or right.get("qid") or "").strip()
    if left_qid and left_qid == right_qid:
        return {"matched_by": "exact_wikidata_qid", "identifier": left_qid}

    if left_kind == "edition":
        shared_isbns = sorted(_entity_isbns(left) & _entity_isbns(right))
        if shared_isbns:
            return {"matched_by": "validated_isbn", "identifier": shared_isbns[0]}

    return None


def generate_candidates(
    left_entities: list[dict[str, Any]],
    right_entities: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Stage B: Block candidates by normalized title/name tokens or ISBNs to avoid all-pairs."""
    blocks: dict[str, list[dict[str, Any]]] = {}
    for entity in right_entities:
        kind = str(entity.get("entity_type") or entity.get("kind") or "work")
        title = normalize_title(str(entity.get("title") or entity.get("name") or ""))
        for token in title.split():
            if len(token) >= 3:
                blocks.setdefault(f"{kind}:tok:{token}", []).append(entity)
        for isbn in _entity_isbns(entity):
            blocks.setdefault(f"{kind}:isbn:{isbn}", []).append(entity)
        qid = str(entity.get("wikidata_qid") or entity.get("qid") or "").strip()
        if qid:
            blocks.setdefault(f"{kind}:qid:{qid}", []).append(entity)

    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    seen: set[tuple[str, str]] = set()
    for left in left_entities:
        kind = str(left.get("entity_type") or left.get("kind") or "work")
        title = normalize_title(str(left.get("title") or left.get("name") or ""))
        keys = [f"{kind}:tok:{t}" for t in title.split() if len(t) >= 3]
        keys.extend(f"{kind}:isbn:{isbn}" for isbn in _entity_isbns(left))
        qid = str(left.get("wikidata_qid") or left.get("qid") or "").strip()
        if qid:
            keys.append(f"{kind}:qid:{qid}")

        left_id = str(left.get("source_id") or id(left))
        for key in keys:
            for right in blocks.get(key, []):
                right_id = str(right.get("source_id") or id(right))
                pair_key = (left_id, right_id)
                if pair_key not in seen:
                    seen.add(pair_key)
                    pairs.append((left, right))
    return pairs


def extract_match_features(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Stage C: Extract interpretable similarity and contradiction features."""
    left_title = normalize_title(str(left.get("title") or left.get("name") or ""))
    right_title = normalize_title(str(right.get("title") or right.get("name") or ""))
    title_similarity = round(float(fuzz.token_sort_ratio(left_title, right_title)) / 100.0, 4) if left_title and right_title else 0.0

    left_authors = {normalize_title(str(a.get("name") if isinstance(a, dict) else a)) for a in (left.get("authors") or [])}
    right_authors = {normalize_title(str(a.get("name") if isinstance(a, dict) else a)) for a in (right.get("authors") or [])}
    left_authors.discard("")
    right_authors.discard("")
    author_agreement = bool(left_authors & right_authors)
    author_conflict = bool(left_authors and right_authors and not (left_authors & right_authors))

    left_lang = normalize_language(left.get("language") or left.get("original_language"))
    right_lang = normalize_language(right.get("language") or right.get("original_language"))
    language_consistent = bool(left_lang and right_lang and left_lang == right_lang)
    language_conflict = bool(left_lang and right_lang and left_lang != right_lang)

    y_left = _extract_year(left.get("publication_date") or left.get("first_publish_date"))
    y_right = _extract_year(right.get("publication_date") or right.get("first_publish_date"))
    date_compatible = y_left is not None and y_right is not None and abs(y_left - y_right) <= 2

    det = deterministic_match(left, right)
    return {
        "deterministic_match": det,
        "title_similarity": title_similarity,
        "author_agreement": author_agreement,
        "author_conflict": author_conflict,
        "language_consistent": language_consistent,
        "language_conflict": language_conflict,
        "date_compatible": date_compatible,
    }


def score_match(features: dict[str, Any]) -> dict[str, Any]:
    """Stage D: Interpretable rule-based scoring; heuristic only, not a calibrated probability."""
    if features.get("deterministic_match"):
        return {
            "score": 100,
            "contributions": {"deterministic_match": 100},
            "score_method": "interpretable_rule_baseline; not a calibrated probability",
        }

    contributions: dict[str, int] = {}
    contributions["title_similarity"] = round(float(features.get("title_similarity", 0.0)) * 45)
    if features.get("author_agreement"):
        contributions["author_agreement"] = 25
    if features.get("language_consistent"):
        contributions["language_consistent"] = 15
    if features.get("date_compatible"):
        contributions["date_compatible"] = 10
    if features.get("author_conflict"):
        contributions["author_conflict"] = -35
    if features.get("language_conflict"):
        contributions["language_conflict"] = -20

    score = max(0, min(100, sum(contributions.values())))
    return {
        "score": score,
        "contributions": contributions,
        "score_method": "interpretable_rule_baseline; not a calibrated probability",
    }


def decide_match(features: dict[str, Any], scored: dict[str, Any]) -> str:
    """Stage E: Map features and score to an explicit match decision state."""
    if features.get("deterministic_match"):
        return MatchDecision.AUTOMATICALLY_ACCEPTED.value
    if features.get("author_conflict") or features.get("language_conflict"):
        return MatchDecision.CONFLICTING_EVIDENCE.value
    if scored["score"] >= 85:
        return MatchDecision.AUTOMATICALLY_ACCEPTED.value
    if scored["score"] >= 55:
        return MatchDecision.AWAITING_REVIEW.value
    return MatchDecision.REJECTED.value


def run_entity_matching(
    left_entities: list[dict[str, Any]],
    right_entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run Stages A-E across two entity collections and return explainable match records."""
    decisions: list[dict[str, Any]] = []
    for left, right in generate_candidates(left_entities, right_entities):
        features = extract_match_features(left, right)
        scored = score_match(features)
        decision = decide_match(features, scored)
        decisions.append(
            {
                "left_id": left.get("source_id"),
                "right_id": right.get("source_id"),
                "entity_type": left.get("entity_type") or left.get("kind") or "work",
                "decision": decision,
                "score": scored["score"],
                "contributions": scored["contributions"],
                "features": features,
                "score_method": scored["score_method"],
            }
        )
    return decisions


def write_match_decisions(decisions: list[dict[str, Any]], output_path: Path) -> Path:
    """Persist match decisions and feature explanations as JSONL."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as f:
        for row in decisions:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return output_path
