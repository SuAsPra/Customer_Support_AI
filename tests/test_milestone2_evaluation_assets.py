import json
from pathlib import Path

from data.evaluation.evaluate_sentiment import score_predictions

ROOT = Path(__file__).resolve().parents[1]


def test_sentiment_messages_have_complete_human_review_metadata():
    dataset = json.loads((ROOT / "data/evaluation/sentiment_dataset.json").read_text(encoding="utf-8"))
    assert len(dataset["messages"]) == 30
    assert dataset["label_status"] == "validated"
    assert dataset["reviewer"] == "Shashank Sekhar Jena"
    assert dataset["review_date"] == "2026-12-13"
    assert all(row["gold_sentiment"] in {"Positive", "Neutral", "Negative"} for row in dataset["messages"])
    assert all(row["label_review_status"] == "reviewed" for row in dataset["messages"])
    assert len({row["id"] for row in dataset["messages"]}) == 30


def test_recommendation_acceptance_set_retains_31_and_adds_vague_and_unanswerable():
    dataset = json.loads((ROOT / "data/evaluation/recommendation_acceptance_questions.json").read_text(encoding="utf-8"))
    questions = dataset["questions"]
    assert len(questions) == 41
    assert sum(row["category"] == "answerable_specific" for row in questions) == 31
    assert sum(row["category"] == "vague" for row in questions) == 5
    assert sum(row["category"] == "unanswerable" for row in questions) == 5
    assert all(row["expected_outcome"] == "no_evidence" for row in questions if row["category"] != "answerable_specific")


def test_sentiment_scorer_reports_macro_metrics_and_individual_errors():
    messages = [
        {"id": "1", "gold_sentiment": "Positive"},
        {"id": "2", "gold_sentiment": "Neutral"},
        {"id": "3", "gold_sentiment": "Negative"},
    ]
    predictions = [
        {"id": "1", "sentiment": "Positive"},
        {"id": "2", "sentiment": "Negative"},
        {"id": "3", "sentiment": "Negative"},
    ]
    metrics = score_predictions(messages, predictions)
    assert metrics["count"] == 3
    assert metrics["accuracy"] == 2 / 3
    assert [row["id"] for row in metrics["failures"]] == ["2"]
    assert set(metrics["per_class"]) == {"Positive", "Neutral", "Negative"}


def test_recommendation_builder_preserves_existing_question_sources():
    from data.evaluation.build_recommendation_dataset import build_dataset

    questions = build_dataset()["questions"]
    assert len(questions) == 41
    assert questions[0]["id"] == "AG-Q01"
    assert questions[0]["expected_source"] == "returns_and_refunds_policy.pdf"
    assert questions[16]["id"] == "SN-001"
    assert questions[16]["expected_source"] == "faq.md"
