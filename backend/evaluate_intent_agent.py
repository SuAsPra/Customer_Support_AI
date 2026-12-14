"""
Evaluate the Intent & Sentiment Agent using the labelled CSV dataset.

Run from the backend folder:
    python evaluate_intent_agent.py

This makes one LLM call per dataset row. It may consume API quota.
"""

import csv
from collections import defaultdict
from pathlib import Path

from app.agents.agent_service import analyze_customer_message


DATASET_PATH = Path(__file__).with_name("intent_sentiment_test_dataset.csv")
FIELDS = ("intent", "sentiment", "emotion", "urgency")


def normalize(value):
    return str(value or "").strip().lower()


def main():
    if not DATASET_PATH.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATASET_PATH}"
        )

    totals = defaultdict(int)
    correct = defaultdict(int)
    results = []

    with DATASET_PATH.open("r", newline="", encoding="utf-8") as file:
        test_cases = list(csv.DictReader(file))

    print(f"Running {len(test_cases)} labelled test cases...\n")

    for index, case in enumerate(test_cases, start=1):
        try:
            prediction = analyze_customer_message(
                customer_message=case["message"],
                conversation_history=[]
            )

            row_result = {
                "case": index,
                "message": case["message"],
                "prediction": prediction,
                "matches": {}
            }

            for field in FIELDS:
                expected = normalize(case[f"expected_{field}"])
                actual = normalize(prediction.get(field))
                totals[field] += 1
                is_correct = expected == actual
                if is_correct:
                    correct[field] += 1
                row_result["matches"][field] = (
                    expected, actual, is_correct
                )

            results.append(row_result)

            print(
                f"{index:02d}/{len(test_cases)} "
                f"Intent: {normalize(prediction.get('intent'))} | "
                f"Sentiment: {normalize(prediction.get('sentiment'))} | "
                f"Emotion: {normalize(prediction.get('emotion'))} | "
                f"Urgency: {normalize(prediction.get('urgency'))}"
            )

        except Exception as error:
            print(f"{index:02d}/{len(test_cases)} ERROR: {error}")
            for field in FIELDS:
                totals[field] += 1
            results.append({
                "case": index,
                "message": case["message"],
                "prediction": {},
                "matches": {}
            })

    print("\n========== ACCURACY REPORT ==========")
    for field in FIELDS:
        accuracy = (
            correct[field] / totals[field] * 100
            if totals[field] else 0
        )
        print(
            f"{field.capitalize():12s}: "
            f"{correct[field]}/{totals[field]} "
            f"({accuracy:.2f}%)"
        )

    overall_total = sum(totals.values())
    overall_correct = sum(correct.values())
    overall_accuracy = (
        overall_correct / overall_total * 100
        if overall_total else 0
    )

    print(
        f"\nOverall label accuracy: "
        f"{overall_correct}/{overall_total} "
        f"({overall_accuracy:.2f}%)"
    )

    # Save a detailed CSV so incorrect predictions can be reviewed.
    report_path = Path(__file__).with_name("intent_agent_evaluation_report.csv")
    with report_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            "case", "message",
            "expected_intent", "predicted_intent", "intent_correct",
            "expected_sentiment", "predicted_sentiment", "sentiment_correct",
            "expected_emotion", "predicted_emotion", "emotion_correct",
            "expected_urgency", "predicted_urgency", "urgency_correct"
        ])

        for result, case in zip(results, test_cases):
            pred = result["prediction"]
            matches = result["matches"]

            def match_value(field):
                return matches.get(field, ("", "", False))

            writer.writerow([
                result["case"],
                result["message"],
                case["expected_intent"], pred.get("intent", ""),
                match_value("intent")[2],
                case["expected_sentiment"], pred.get("sentiment", ""),
                match_value("sentiment")[2],
                case["expected_emotion"], pred.get("emotion", ""),
                match_value("emotion")[2],
                case["expected_urgency"], pred.get("urgency", ""),
                match_value("urgency")[2],
            ])

    print(f"\nDetailed report saved to: {report_path}")


if __name__ == "__main__":
    main()
