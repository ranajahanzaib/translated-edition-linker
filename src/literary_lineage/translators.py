"""Expand translator credit extraction across edition fields and resolve translator identities."""
from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from .core import normalize_title


class ContributorRole(StrEnum):
    TRANSLATOR = "translator"
    CO_TRANSLATOR = "co_translator"
    REVISING_TRANSLATOR = "revising_translator"
    EDITOR = "editor"
    ADAPTER = "adapter"
    ANNOTATOR = "annotator"
    ILLUSTRATOR = "illustrator"
    INTRODUCTION_AUTHOR = "introduction_author"


_TRANSLATOR_ROLES = {
    ContributorRole.TRANSLATOR,
    ContributorRole.CO_TRANSLATOR,
    ContributorRole.REVISING_TRANSLATOR,
}

_ROLE_PATTERNS: list[tuple[re.Pattern[str], ContributorRole]] = [
    (re.compile(r"\b(revis(?:ed|ing)\s+translat(?:or|ion)|revised\s+by)\b", re.I), ContributorRole.REVISING_TRANSLATOR),
    (re.compile(r"\b(co-?translat(?:or|ed))\b", re.I), ContributorRole.CO_TRANSLATOR),
    (re.compile(r"\b(translat(?:or|ed|ion)|traduit|traduction|übersetzt|übersetzung|traducido|traducción|traduzione|vertaling|vertaald|перевод)\b|ترجمہ|ترجمه|ترجمة|译|譯", re.I), ContributorRole.TRANSLATOR),
    (re.compile(r"\b(edit(?:or|ed))\b", re.I), ContributorRole.EDITOR),
    (re.compile(r"\b(adapt(?:or|er|ed|ation))\b", re.I), ContributorRole.ADAPTER),
    (re.compile(r"\b(annotat(?:or|ed|ion))\b", re.I), ContributorRole.ANNOTATOR),
    (re.compile(r"\b(illustrat(?:or|ed|ion))\b", re.I), ContributorRole.ILLUSTRATOR),
    (re.compile(r"\b(introduction\s+by|preface\s+by|foreword\s+by)\b", re.I), ContributorRole.INTRODUCTION_AUTHOR),
]

_TEXT_CREDIT_PATTERNS: list[tuple[re.Pattern[str], ContributorRole]] = [
    (
        re.compile(
            r"(?:translation\s+revised\s+by|revised\s+translation\s+by)\s+([A-ZÀ-ÖØ-Þ][\w\s.,'\-]{1,80}?)(?=[.;\n]|$)",
            re.I,
        ),
        ContributorRole.REVISING_TRANSLATOR,
    ),
    (
        re.compile(
            r"(?:(?:english|french|german|spanish|urdu|arabic|russian)?\s*translat(?:ed|ion)\s+by|traduit\s+par|traduction\s+de|übersetzt\s+von|traducido\s+por|traducción\s+de|traduzione\s+di|vertaling(?:\s+\[[^\]]+\])?:?|перевод(?:\s+с\s+[^\s:]+)?:?)\s+([A-ZÀ-ÖØ-Þa-zà-öø-ÿ][\w\s.,'\-&]{1,80}?)(?=[.;\n]|$)",
            re.I,
        ),
        ContributorRole.TRANSLATOR,
    ),
    (
        re.compile(r"(?:ترجمہ|ترجمه|ترجمة)\s*[:：]?\s*([^\n.;،]+)", re.UNICODE),
        ContributorRole.TRANSLATOR,
    ),
]

_SPLIT_NAMES_RE = re.compile(r"\s+(?:and|&|et|und|y)\s+|,\s+(?=[A-ZÀ-ÖØ-Þ])")


def _classify_role(role_text: str | None) -> ContributorRole | None:
    if not isinstance(role_text, str) or not role_text.strip():
        return None
    for pattern, role in _ROLE_PATTERNS:
        if pattern.search(role_text):
            return role
    return None


def _note_text(notes: Any) -> str:
    if isinstance(notes, str):
        return notes
    if isinstance(notes, dict) and isinstance(notes.get("value"), str):
        return notes["value"]
    return ""


def _split_contributor_names(raw_name: str) -> list[str]:
    parts = [p.strip(" .;:") for p in _SPLIT_NAMES_RE.split(raw_name) if p.strip(" .;:")]
    return parts if len(parts) > 1 else [raw_name.strip(" .;:")]


def extract_translator_credits(edition: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Extract translator and non-translator contributor credits with exact text and offsets."""
    source_id = str(edition.get("source_id") or "")
    translator_credits: list[dict[str, Any]] = []
    other_credits: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    by_statement = edition.get("by_statement") if isinstance(edition.get("by_statement"), str) else ""
    statement_norm = normalize_title(by_statement)
    statement_tokens = set(statement_norm.split())

    for item in edition.get("contributions") or []:
        name = item if isinstance(item, str) else item.get("name") if isinstance(item, dict) else None
        raw_role = item.get("role") if isinstance(item, dict) else None
        if isinstance(name, str) and not raw_role:
            match = re.match(
                r"^(.*?),\s*(revised\s+translation|co-?translator|translator|translation|translated\s+by|editor|adapter|annotator|illustrator)$",
                name.strip(),
                re.I,
            )
            if match:
                name, raw_role = match.group(1), match.group(2)
        if not isinstance(name, str) or not name.strip():
            continue

        role = _classify_role(raw_role)
        name_clean = name.strip()
        name_tokens = set(normalize_title(name_clean).split())
        statement_support = bool(name_tokens) and name_tokens.issubset(statement_tokens) and any(
            pat.search(by_statement) for pat, r in _ROLE_PATTERNS if r in _TRANSLATOR_ROLES
        )

        if role is None and statement_support:
            role = ContributorRole.TRANSLATOR
        if role is None:
            continue

        entry = {
            "name_as_recorded": name_clean,
            "role": role.value,
            "role_as_recorded": raw_role,
            "extraction_method": "structured_role" if raw_role else "by_statement_name_match",
            "confidence_category": "source_attributed_candidate",
            "identity_status": "unresolved",
            "evidence": {
                "source_id": source_id,
                "field": "contributions",
                "exact_text": item if isinstance(item, str) else name_clean,
            },
        }
        key = (name_clean.casefold(), role.value)
        if key not in seen:
            seen.add(key)
            if role in _TRANSLATOR_ROLES:
                translator_credits.append(entry)
            else:
                other_credits.append(entry)

    text_fields = [
        ("by_statement", by_statement),
        ("notes", _note_text(edition.get("notes"))),
        ("translation_statement", edition.get("translation_statement") if isinstance(edition.get("translation_statement"), str) else ""),
    ]
    for field_name, text in text_fields:
        if not text.strip():
            continue
        for pattern, default_role in _TEXT_CREDIT_PATTERNS:
            for match in pattern.finditer(text):
                raw_span_name = match.group(1).strip()
                names = _split_contributor_names(raw_span_name)
                role = ContributorRole.CO_TRANSLATOR if len(names) > 1 and default_role == ContributorRole.TRANSLATOR else default_role
                for person_name in names:
                    if not person_name:
                        continue
                    key = (person_name.casefold(), role.value)
                    if key in seen:
                        continue
                    seen.add(key)
                    translator_credits.append(
                        {
                            "name_as_recorded": person_name,
                            "role": role.value,
                            "role_as_recorded": role.value,
                            "extraction_method": f"{field_name}_pattern",
                            "confidence_category": "source_attributed_candidate",
                            "identity_status": "unresolved",
                            "evidence": {
                                "source_id": source_id,
                                "field": field_name,
                                "exact_text": match.group(0),
                                "span": [match.start(), match.end()],
                            },
                        }
                    )

    return {
        "translator_credit_candidates": translator_credits,
        "other_contributor_credits": other_credits,
    }


def resolve_translator_identities(
    credits: list[dict[str, Any]],
    wikidata_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Resolve translator credits using explicit Wikidata QIDs/identifiers; never merge by name alone."""
    wd_translators: dict[str, str] = {}
    if isinstance(wikidata_context, dict):
        for stmt in wikidata_context.get("statements", []):
            if not isinstance(stmt, dict) or stmt.get("rank") == "deprecated":
                continue
            label = str(stmt.get("translator_label") or "").strip()
            qid = str(stmt.get("translator_qid") or "").strip()
            if label and qid:
                wd_translators[normalize_title(label)] = qid

    resolved: list[dict[str, Any]] = []
    for credit in credits:
        updated = dict(credit)
        name = str(updated.get("name_as_recorded") or "").strip()
        norm = normalize_title(name)
        if updated.get("person_id") or updated.get("qid"):
            updated["identity_status"] = "resolved"
        elif norm in wd_translators:
            updated["qid"] = wd_translators[norm]
            updated["identity_status"] = "resolved_via_wikidata"
        else:
            updated["identity_status"] = "unresolved"
        resolved.append(updated)
    return resolved
