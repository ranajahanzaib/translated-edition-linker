"""Research evaluation suite with work/author-disjoint splits and calibration/abstention metrics."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import Evidence, classify_translation

_POSITIVE_LABELS = {
    "supported_translation",
    "probable_translation",
    "possible_translation",
}

_ABSTAIN_LABELS = {"unresolved", "unclassified_version"}


def load_benchmark(path: Path) -> list[dict[str, Any]]:
    """Load JSONL benchmark records from disk."""
    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def split_work_author_disjoint(
    records: list[dict[str, Any]],
    test_ratio: float = 0.3,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition records into train/test splits with zero shared work_id or author_id."""
    if not records:
        return [], []
    # Build connected components over (work_id, author_id) so neither leaks across splits
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for idx, row in enumerate(records):
        w = f"w:{row.get('work_id') or idx}"
        a = f"a:{row.get('author_id') or idx}"
        union(w, a)

    clusters: dict[str, list[dict[str, Any]]] = {}
    for idx, row in enumerate(records):
        root = find(f"w:{row.get('work_id') or idx}")
        clusters.setdefault(root, []).append(row)

    sorted_clusters = sorted(clusters.values(), key=lambda g: (len(g), str(g[0].get("record_id", ""))))
    target_test = max(1, round(len(records) * test_ratio))
    test: list[dict[str, Any]] = []
    train: list[dict[str, Any]] = []
    for group in sorted_clusters:
        if len(test) < target_test:
            test.extend(group)
        else:
            train.extend(group)
    return train, test


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if (precision + recall) > 0 else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def evaluate_classifier(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate classify_translation on benchmark records with abstention, calibration, and language metrics."""
    tp = fp = tn = fn = abstained = 0
    brier_terms: list[float] = []
    by_lang: dict[str, dict[str, int]] = {}

    for row in records:
        ev = [Evidence.model_validate(item) for item in row.get("evidence", [])]
        result = classify_translation(ev, row.get("source_language"), row.get("target_language"))
        expected = row.get("expected_is_translation")
        tgt = str(row.get("target_language") or "unknown")
        lang_counts = by_lang.setdefault(tgt, {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "abstained": 0, "total": 0})
        lang_counts["total"] += 1

        if result.label in _ABSTAIN_LABELS or expected is None:
            abstained += 1
            lang_counts["abstained"] += 1
            continue

        predicted_pos = result.label in _POSITIVE_LABELS
        prob = float(result.confidence) / 100.0
        brier_terms.append((prob - (1.0 if expected else 0.0)) ** 2)

        if predicted_pos and expected is True:
            tp += 1
            lang_counts["tp"] += 1
        elif predicted_pos and expected is False:
            fp += 1
            lang_counts["fp"] += 1
        elif not predicted_pos and expected is False:
            tn += 1
            lang_counts["tn"] += 1
        else:
            fn += 1
            lang_counts["fn"] += 1

    total = len(records)
    evaluated = tp + fp + tn + fn
    metrics = _prf(tp, fp, fn)
    accuracy = round((tp + tn) / evaluated, 4) if evaluated > 0 else 0.0
    coverage = round(evaluated / total, 4) if total > 0 else 0.0
    abstention_rate = round(abstained / total, 4) if total > 0 else 0.0
    brier_score = round(sum(brier_terms) / len(brier_terms), 4) if brier_terms else None

    language_breakdown = {
        lang: {
            **_prf(c["tp"], c["fp"], c["fn"]),
            "total": c["total"],
            "abstained": c["abstained"],
        }
        for lang, c in sorted(by_lang.items())
    }

    return {
        "total_records": total,
        "evaluated_records": evaluated,
        "abstained_records": abstained,
        "abstention_rate": abstention_rate,
        "coverage": coverage,
        "accuracy_on_covered": accuracy,
        **metrics,
        "brier_score": brier_score,
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "abstained": abstained},
        "by_language": language_breakdown,
    }
