from __future__ import annotations
import re, unicodedata
from enum import StrEnum
from pydantic import BaseModel, Field

class EvidenceType(StrEnum):
    EXPLICIT_TRANSLATION = "explicit_translation"
    EXPLICIT_SOURCE_TITLE_RELATIONSHIP = "explicit_source_title_relationship"
    VERIFIED_TRANSLATOR_CREDIT = "verified_translator_credit"
    TRANSLATOR_CREDIT_CANDIDATE = "translator_credit_candidate"
    DOCUMENTED_LANGUAGE_PAIR = "documented_language_pair"
    LANGUAGE_CHANGE = "language_change"
    COMPATIBLE_WORK_IDENTITY = "compatible_work_identity"
    CROSS_SOURCE_CORROBORATION = "cross_source_corroboration"
    EDITION_LINK = "edition_link"
    CONTRADICTORY = "contradictory"
    SAME_EXPRESSION = "same_expression"
    REPRINT = "reprint"
    REVISION = "revision"
    ABRIDGEMENT = "abridgement"
    ADAPTATION = "adaptation"
    BILINGUAL = "bilingual"
    COMPILATION = "compilation"
    RETELLING = "retelling"
    FORMAT_VARIANT = "format_variant"

class Evidence(BaseModel):
    evidence_type: EvidenceType
    source: str
    source_id: str
    detail: str = ""
    independence_group: str | None = None

class Classification(BaseModel):
    label: str
    confidence: float = Field(ge=0, le=100)
    confidence_category: str
    rationale: str
    evidence: list[Evidence]
    supporting_evidence: list[Evidence]
    contradictory_evidence: list[Evidence]
    independent_support_groups: int
    coexisting_relationships: list[str] = Field(default_factory=list)
    score_method: str = "maximum evidence-family weight per independent source group; heuristic only, not a calibrated probability"

def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))
    return re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).strip()

def normalize_language(value: str | None) -> str | None:
    if not value: return None
    value=value.strip().lower()
    aliases={"eng":"en","english":"en","fre":"fr","french":"fr","fra":"fr","ger":"de","german":"de","deu":"de","spa":"es","spanish":"es","rus":"ru","russian":"ru","ara":"ar","arabic":"ar","urd":"ur","urdu":"ur","per":"fa","persian":"fa","chi":"zh","chinese":"zh","jpn":"ja","japanese":"ja","ita":"it","italian":"it","por":"pt","portuguese":"pt","pol":"pl","polish":"pl","nld":"nl","dut":"nl","dutch":"nl","nl":"nl","jpn":"ja","japanese":"ja","zho":"zh","chi":"zh","cmn":"zh","fas":"fa","per":"fa","ara":"ar","heb":"he","ell":"el","gre":"el","tur":"tr","kor":"ko","hin":"hi","ben":"bn","swe":"sv","dan":"da","nor":"no","fin":"fi","ces":"cs","cze":"cs","hun":"hu","ron":"ro","rum":"ro","ukr":"uk","vie":"vi","tha":"th","ind":"id","msa":"ms","may":"ms","cat":"ca","yid":"yi","lat":"la","grc":"grc"}
    return aliases.get(value, value if re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", value) else None)

_EVIDENCE_WEIGHTS = {
    EvidenceType.EXPLICIT_TRANSLATION: 50,
    EvidenceType.EXPLICIT_SOURCE_TITLE_RELATIONSHIP: 40,
    EvidenceType.VERIFIED_TRANSLATOR_CREDIT: 15,
    EvidenceType.DOCUMENTED_LANGUAGE_PAIR: 15,
    EvidenceType.COMPATIBLE_WORK_IDENTITY: 20,
    EvidenceType.CROSS_SOURCE_CORROBORATION: 15,
    EvidenceType.TRANSLATOR_CREDIT_CANDIDATE: 5,
    EvidenceType.LANGUAGE_CHANGE: 5,
}

_OTHER_RELATIONSHIPS = {
    EvidenceType.REPRINT: "reprint",
    EvidenceType.REVISION: "revision",
    EvidenceType.ABRIDGEMENT: "abridgement",
    EvidenceType.ADAPTATION: "adaptation",
    EvidenceType.BILINGUAL: "bilingual",
    EvidenceType.COMPILATION: "compilation",
    EvidenceType.RETELLING: "retelling",
    EvidenceType.FORMAT_VARIANT: "format_variant",
}


def _evidence_group(item: Evidence) -> str:
    if declared_group := (item.independence_group or "").strip():
        return declared_group.casefold()
    if item.source.strip() or item.source_id.strip():
        return f"{item.source.strip().casefold()}:{item.source_id.strip().casefold()}"
    return f"unattributed:{item.evidence_type.value}"


def _confidence_category(score: int) -> str:
    if score >= 95:
        return "very_high"
    if score >= 80:
        return "high"
    if score >= 60:
        return "moderate"
    if score >= 40:
        return "low"
    return "insufficient"


def classify_translation(
    evidence: list[Evidence],
    source_language: str | None,
    target_language: str | None,
) -> Classification:
    """Return an inspectable heuristic assessment; never a calibrated probability.

    Evidence from one source record contributes only its strongest positive
    evidence family. This prevents several copied fields from being counted as
    independent corroboration. Callers should provide independence_group when
    records derive from the same upstream assertion.
    """
    unique: list[Evidence] = []
    seen: set[tuple[str, str, str, str, str | None]] = set()
    for item in evidence:
        identity = (
            item.evidence_type.value,
            item.source.strip().casefold(),
            item.source_id.strip().casefold(),
            item.detail,
            item.independence_group,
        )
        if identity not in seen:
            seen.add(identity)
            unique.append(item)

    contradictory = [item for item in unique if item.evidence_type == EvidenceType.CONTRADICTORY]
    positive = [item for item in unique if item.evidence_type in _EVIDENCE_WEIGHTS]
    language_pair_documented = any(item.evidence_type == EvidenceType.DOCUMENTED_LANGUAGE_PAIR for item in positive)
    language_change_asserted = any(item.evidence_type == EvidenceType.LANGUAGE_CHANGE for item in positive)
    source_code = normalize_language(source_language)
    target_code = normalize_language(target_language)
    languages_differ = bool(source_code and target_code and source_code != target_code)
    language_evidence_not_usable = (language_pair_documented or language_change_asserted) and not languages_differ
    if language_evidence_not_usable:
        positive = [item for item in positive if item.evidence_type not in {EvidenceType.DOCUMENTED_LANGUAGE_PAIR, EvidenceType.LANGUAGE_CHANGE}]

    weights_by_group: dict[str, int] = {}
    group_types: dict[str, set[EvidenceType]] = {}
    for item in positive:
        group = _evidence_group(item)
        group_types.setdefault(group, set()).add(item.evidence_type)
        weights_by_group[group] = max(weights_by_group.get(group, 0), _EVIDENCE_WEIGHTS[item.evidence_type])

    support_score = min(100, sum(weights_by_group.values()))
    penalties_by_group: dict[str, int] = {}
    for item in contradictory:
        group = _evidence_group(item)
        penalties_by_group[group] = max(penalties_by_group.get(group, 0), 35)
    confidence = max(0, support_score - min(60, sum(penalties_by_group.values())))
    support_groups = len(weights_by_group)

    kinds = {item.evidence_type for item in unique}
    positive_relationship_evidence = bool(
        kinds & {
            EvidenceType.EXPLICIT_TRANSLATION,
            EvidenceType.EXPLICIT_SOURCE_TITLE_RELATIONSHIP,
            EvidenceType.VERIFIED_TRANSLATOR_CREDIT,
        }
    )
    explicit = EvidenceType.EXPLICIT_TRANSLATION in kinds
    if contradictory:
        label = "unresolved"
        rationale = "Contradictory evidence is present; preserve both sides and send the relationship for review."
    elif positive_relationship_evidence and confidence >= 80 and support_groups >= 2:
        label = "supported_translation"
        rationale = "Multiple independent evidence groups support a translation relationship; the score remains an uncalibrated heuristic."
    elif positive_relationship_evidence and confidence >= 60 and support_groups >= 2:
        label = "probable_translation"
        rationale = "Independent evidence groups support a translation lead, but review is still required."
    elif positive_relationship_evidence and confidence >= 40:
        label = "possible_translation"
        rationale = "A source relationship assertion or verified translator credit supports review, but evidence is limited."
    elif EvidenceType.SAME_EXPRESSION in kinds:
        label = "ordinary_edition"
        rationale = "Evidence identifies the same expression; this record is not counted as a new translation."
    elif EvidenceType.REPRINT in kinds:
        label = "reprint"
        rationale = "Evidence identifies a reprint relationship rather than a new translation."
    elif EvidenceType.REVISION in kinds:
        label = "revision"
        rationale = "Evidence identifies a revised version; translation status remains separate."
    elif EvidenceType.ABRIDGEMENT in kinds:
        label = "abridgement"
        rationale = "Evidence identifies an abridgement; translation status remains separate."
    elif EvidenceType.ADAPTATION in kinds:
        label = "adaptation"
        rationale = "Evidence identifies an adaptation; translation status remains separate."
    else:
        label = "unclassified_version"
        rationale = "The available evidence does not establish a translation or a more specific version relationship."

    coexisting = sorted({value for kind, value in _OTHER_RELATIONSHIPS.items() if kind in kinds})
    if explicit and coexisting and label != "unresolved":
        rationale += " Translation evidence may coexist with another version relationship."
    elif language_evidence_not_usable:
        rationale += " The documented language fields do not show a language change, so they were not counted as translation support."

    return Classification(
        label=label,
        confidence=confidence,
        confidence_category=_confidence_category(confidence),
        rationale=rationale,
        evidence=unique,
        supporting_evidence=positive,
        contradictory_evidence=contradictory,
        independent_support_groups=support_groups,
        coexisting_relationships=coexisting,
    )


def assess_edition_translation(edition: dict, wikidata_context: dict | None = None) -> dict:
    """Classify source-declared evidence on one edition, optionally corroborated by Wikidata."""
    source_id = str(edition.get("source_id") or "")
    group = f"openlibrary:{source_id}" if source_id else "openlibrary:unidentified-edition"
    evidence: list[Evidence] = []
    assertion = edition.get("translation_of")
    if isinstance(assertion, str) and assertion.strip():
        evidence.append(Evidence(
            evidence_type=EvidenceType.EXPLICIT_SOURCE_TITLE_RELATIONSHIP,
            source="Open Library",
            source_id=source_id,
            detail=f"translation_of: {assertion.strip()}",
            independence_group=group,
        ))

    source_languages = edition.get("translated_from")
    if not isinstance(source_languages, list):
        source_languages = [source_languages] if source_languages is not None else []
    source_codes = sorted({
        code for value in source_languages
        if (code := normalize_language(_language_value(value))) is not None
    })
    target_languages = edition.get("languages")
    if not isinstance(target_languages, list):
        target_languages = [target_languages] if target_languages is not None else []
    target_codes = sorted({
        code for value in target_languages
        if (code := normalize_language(_language_value(value))) is not None
    })

    # A one-to-one source/target declaration supports a language-pair feature.
    # Multiple languages are preserved but are not paired by guesswork.
    if len(source_codes) == 1 and len(target_codes) == 1:
        evidence.append(Evidence(
            evidence_type=EvidenceType.DOCUMENTED_LANGUAGE_PAIR,
            source="Open Library",
            source_id=source_id,
            detail=f"translated_from={source_codes[0]}; languages={target_codes[0]}",
            independence_group=group,
        ))

    for credit in edition.get("translator_credit_candidates", []):
        if isinstance(credit, dict) and str(credit.get("name_as_recorded") or "").strip():
            evidence.append(Evidence(
                evidence_type=EvidenceType.TRANSLATOR_CREDIT_CANDIDATE,
                source="Open Library",
                source_id=source_id,
                detail=f"Source-attributed translator mention: {credit['name_as_recorded']}",
                independence_group=group,
            ))

    matched_wikidata_statements: list[dict] = []
    if isinstance(wikidata_context, dict):
        work_qid = str(wikidata_context.get("work_qid") or "").strip()
        wd_group = f"wikidata:{work_qid}" if work_qid else "wikidata:unidentified-work"
        edition_translator_names = {
            normalize_title(str(c.get("name_as_recorded") or ""))
            for c in edition.get("translator_credit_candidates", [])
            if isinstance(c, dict) and str(c.get("name_as_recorded") or "").strip()
        }
        for stmt in wikidata_context.get("statements", []):
            if not isinstance(stmt, dict) or stmt.get("rank") == "deprecated":
                continue
            stmt_lang = normalize_language(stmt.get("language_label"))
            if stmt_lang and target_codes and stmt_lang not in target_codes:
                continue
            matched_wikidata_statements.append(stmt)
            stmt_id = str(stmt.get("version_qid") or work_qid or "wikidata")
            evidence.append(Evidence(
                evidence_type=EvidenceType.CROSS_SOURCE_CORROBORATION,
                source="Wikidata",
                source_id=stmt_id,
                detail=f"Wikidata {stmt.get('property', 'P747')} rank={stmt.get('rank', 'normal')}",
                independence_group=wd_group,
            ))
            wd_translator = str(stmt.get("translator_label") or "").strip()
            wd_translator_qid = str(stmt.get("translator_qid") or "").strip()
            if wd_translator:
                wd_norm = normalize_title(wd_translator)
                if edition_translator_names and wd_norm and wd_norm not in edition_translator_names:
                    evidence.append(Evidence(
                        evidence_type=EvidenceType.CONTRADICTORY,
                        source="Wikidata",
                        source_id=wd_translator_qid or stmt_id,
                        detail=f"Wikidata P655 translator '{wd_translator}' differs from Open Library credit",
                        independence_group=wd_group,
                    ))
                else:
                    evidence.append(Evidence(
                        evidence_type=EvidenceType.VERIFIED_TRANSLATOR_CREDIT,
                        source="Wikidata",
                        source_id=wd_translator_qid or stmt_id,
                        detail=f"Wikidata P655 translator: {wd_translator}",
                        independence_group=wd_group,
                    ))

    result = classify_translation(
        evidence,
        source_codes[0] if len(source_codes) == 1 else None,
        target_codes[0] if len(target_codes) == 1 else None,
    ).model_dump(mode="json")
    result["source_languages"] = source_codes
    result["target_languages"] = target_codes
    result["review_status"] = "needs_review" if isinstance(assertion, str) and assertion.strip() else "unreviewed"
    result["source_record"] = source_id or None
    if matched_wikidata_statements:
        result["wikidata_statements"] = matched_wikidata_statements
    return result


def _language_value(value: object) -> str | None:
    if isinstance(value, str):
        return value.rsplit("/", 1)[-1]
    if isinstance(value, dict):
        key = value.get("key")
        if isinstance(key, str):
            return key.rsplit("/", 1)[-1]
        code = value.get("code")
        return code if isinstance(code, str) else None
    return None
