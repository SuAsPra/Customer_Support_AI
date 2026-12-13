import argparse
import csv
import json
from pathlib import Path

from app.schemas.agents import EmotionLabel, IntentLabel, SatisfactionTrend
from data.evaluation.evaluate_retrieval_m2 import section_matches, summarize_cases
from data.evaluation.evaluate_sentiment import load_cases
from data.evaluation.reconcile_sentiment import reconcile
from data.evaluation.run_simulator import build_runs


ROOT = Path(__file__).resolve().parents[1]
EVALUATION_DIR = ROOT / "data" / "evaluation"


def test_sentiment_dataset_has_stratified_splits_and_valid_provisional_labels():
    cases = load_cases(EVALUATION_DIR / "sentiment_test_set.jsonl")

    assert len(cases) == 36
    assert len({case["id"] for case in cases}) == 36
    assert sum(case["split"] == "tuning" for case in cases) == 12
    assert sum(case["split"] == "held_out" for case in cases) == 24
    assert {
        case["draft_labels"]["intent"] for case in cases
    } == set(IntentLabel.__args__)
    assert {
        case["draft_labels"]["emotion"] for case in cases
    } == set(EmotionLabel.__args__)
    assert {
        case["draft_labels"]["satisfaction_trend"] for case in cases
    } == set(SatisfactionTrend.__args__)
    held_out = [case for case in cases if case["split"] == "held_out"]
    assert {
        case["draft_labels"]["intent"] for case in held_out
    } == set(IntentLabel.__args__)
    assert {
        case["draft_labels"]["emotion"] for case in held_out
    } == set(EmotionLabel.__args__)
    assert {
        case["draft_labels"]["satisfaction_trend"] for case in held_out
    } == set(SatisfactionTrend.__args__)
    assert all(
        0 <= case["draft_labels"]["frustration_level"] <= 10
        and case.get("adjudicated_labels") is None
        for case in cases
    )


def test_retrieval_dataset_has_vague_context_and_unanswerable_cases():
    questions = json.loads((EVALUATION_DIR / "test_questions.json").read_text(encoding="utf-8"))
    vague_context_cases = [
        question for question in questions
        if question["id"] in {"Q17", "Q18", "Q19", "Q20", "Q21"}
    ]
    unanswerable = [question for question in questions if question.get("answerable") is False]

    assert len(questions) == 32
    assert all(question.get("conversation_history") for question in vague_context_cases)
    assert len(unanswerable) >= 3
    assert all(question["expected_document"] is None for question in unanswerable)


def test_retrieval_metric_summary_separates_answerable_and_no_answer_cases():
    cases = [
        {
            "answerable": True,
            "source_hit_at_k": True,
            "section_hit_at_k": True,
            "correct_no_match": False,
            "keyword_coverage": True,
            "retrieval_ms": 10,
        },
        {
            "answerable": True,
            "source_hit_at_k": False,
            "section_hit_at_k": False,
            "correct_no_match": False,
            "keyword_coverage": False,
            "retrieval_ms": 20,
        },
        {
            "answerable": False,
            "source_hit_at_k": False,
            "section_hit_at_k": False,
            "correct_no_match": True,
            "keyword_coverage": None,
            "retrieval_ms": 30,
        },
        {
            "answerable": False,
            "source_hit_at_k": False,
            "section_hit_at_k": False,
            "correct_no_match": False,
            "keyword_coverage": None,
            "retrieval_ms": 40,
        },
    ]

    metrics = summarize_cases(cases)

    assert metrics["source_hit_at_k"] == 0.5
    assert metrics["section_hit_at_k"] == 0.5
    assert metrics["no_answer_accuracy"] == 0.5
    assert metrics["false_positive_unanswerable"] == 1
    assert metrics["mean_retrieval_ms"] == 25
    assert section_matches("4. Sample Policy", "Sample Policy")


def test_simulator_plan_generates_required_paired_run_matrix():
    runs = build_runs(
        json.loads((EVALUATION_DIR / "simulator_run_plan.json").read_text(encoding="utf-8"))
    )

    assert len(runs) == 12
    assert {run["condition"] for run in runs} == {"helpful", "unhelpful"}
    assert len({run["scenario"]["id"] for run in runs}) == 3
    assert all(len(run["scenario"]["personas"]) == 2 for run in runs)
    assert all(
        len(run["scenario"]["reply_scripts"][run["condition"]]) >= 8
        for run in runs
    )


def test_sentiment_reconciliation_requires_and_records_disagreement_decision(tmp_path):
    dataset_path = tmp_path / "sentiment.jsonl"
    dataset_path.write_text(
        json.dumps(
            {
                "id": "S-test",
                "split": "held_out",
                "current_message": "That is frustrating.",
                "draft_labels": {
                    "intent": "complaint",
                    "emotion": "frustrated",
                    "frustration_level": 5,
                    "satisfaction_trend": "declining",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    fields = [
        "id",
        "intent",
        "emotion",
        "frustration_level_0_to_10",
        "satisfaction_trend",
    ]
    labels = {
        "id": "S-test",
        "intent": "complaint",
        "emotion": "frustrated",
        "frustration_level_0_to_10": "5",
        "satisfaction_trend": "declining",
    }
    reviewer_1 = tmp_path / "reviewer_1.csv"
    reviewer_2 = tmp_path / "reviewer_2.csv"
    for path, emotion in ((reviewer_1, "confused"), (reviewer_2, "angry")):
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields)
            writer.writeheader()
            writer.writerow({**labels, "emotion": emotion})

    template = tmp_path / "adjudication.csv"
    output = tmp_path / "reviewed.jsonl"
    args = argparse.Namespace(
        dataset=str(dataset_path),
        reviewer_1=str(reviewer_1),
        reviewer_2=str(reviewer_2),
        adjudication_csv=None,
        adjudication_template=str(template),
        output=str(output),
    )

    assert reconcile(args) is None
    with template.open(newline="", encoding="utf-8-sig") as file:
        disagreement = next(csv.DictReader(file))
    assert disagreement["field"] == "emotion"

    with template.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "id",
                "field",
                "reviewer_1",
                "reviewer_2",
                "adjudicated_value",
                "rationale",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                **disagreement,
                "adjudicated_value": "frustrated",
                "rationale": "The wording explicitly expresses frustration.",
            }
        )
    args.adjudication_csv = str(template)

    assert reconcile(args) == output
    reviewed_case = load_cases(output)[0]
    assert reviewed_case["adjudicated_labels"]["emotion"] == "frustrated"
    assert reviewed_case["review_annotations"]["reviewer_1"]["emotion"] == "confused"
    assert reviewed_case["review_annotations"]["reviewer_2"]["emotion"] == "angry"
