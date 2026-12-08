import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from literary_lineage.evaluation import (
    evaluate_classifier,
    load_benchmark,
    split_work_author_disjoint,
)

BENCHMARK_PATH = Path(__file__).resolve().parents[2] / "data" / "benchmarks" / "translation_benchmark.jsonl"


def test_split_work_author_disjoint_prevents_leakage():
    records = load_benchmark(BENCHMARK_PATH)
    train, test = split_work_author_disjoint(records, test_ratio=0.3)

    assert train and test
    assert len(train) + len(test) == len(records)
    train_works = {r["work_id"] for r in train}
    test_works = {r["work_id"] for r in test}
    train_authors = {r["author_id"] for r in train}
    test_authors = {r["author_id"] for r in test}

    assert train_works.isdisjoint(test_works)
    assert train_authors.isdisjoint(test_authors)


def test_evaluate_classifier_reports_metrics_calibration_and_abstention():
    records = load_benchmark(BENCHMARK_PATH)
    report = evaluate_classifier(records)

    assert report["total_records"] == 10
    assert report["abstained_records"] == 1
    assert report["evaluated_records"] == 9
    assert report["precision"] == 1.0
    assert report["recall"] == 1.0
    assert report["f1"] == 1.0
    assert report["abstention_rate"] == 0.1
    assert report["brier_score"] is not None
    assert "en" in report["by_language"]
    assert "ur" in report["by_language"]
