"""Run Groq sentiment inference and score only human-validated labels."""
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
LABELS = ("Positive", "Neutral", "Negative")


def score_predictions(messages, predictions):
    by_id = {row["id"]: row for row in predictions}
    gold = {row["id"]: row["gold_sentiment"] for row in messages}
    valid = [row for row in messages if row["gold_sentiment"] in LABELS and row["id"] in by_id]
    if not valid:
        return None
    correct = sum(by_id[row["id"]]["sentiment"] == row["gold_sentiment"] for row in valid)
    per_class = {}
    for label in LABELS:
        tp = sum(gold[row["id"]] == label and by_id[row["id"]]["sentiment"] == label for row in valid)
        fp = sum(gold[row["id"]] != label and by_id[row["id"]]["sentiment"] == label for row in valid)
        fn = sum(gold[row["id"]] == label and by_id[row["id"]]["sentiment"] != label for row in valid)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}
    failures = [
        {"id": row["id"], "gold": row["gold_sentiment"], "predicted": by_id[row["id"]]["sentiment"]}
        for row in valid if by_id[row["id"]]["sentiment"] != row["gold_sentiment"]
    ]
    return {
        "count": len(valid),
        "accuracy": correct / len(valid),
        "macro_precision": sum(per_class[label]["precision"] for label in LABELS) / len(LABELS),
        "macro_recall": sum(per_class[label]["recall"] for label in LABELS) / len(LABELS),
        "macro_f1": sum(per_class[label]["f1"] for label in LABELS) / len(LABELS),
        "per_class": per_class,
        "failures": failures,
    }


async def run_inference(messages, predictions, prediction_path, interval_seconds):
    from app.schemas.analysis import IntentSentimentInput
    from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
    from app.services.llm.groq_provider import get_llm_provider
    from app.services.llm.provider import LLMRateLimitError

    provider = get_llm_provider()
    agent = IntentSentimentAnalysisAgent(llm_provider=provider, temperature=0.0)
    completed = {row["id"] for row in predictions}
    for row in messages:
        if row["id"] in completed:
            continue
        if predictions:
            await asyncio.sleep(interval_seconds)
        for attempt in range(6):
            try:
                result = await agent.analyze_sentiment(IntentSentimentInput(customer_message=row["customer_message"]))
                break
            except LLMRateLimitError:
                if attempt == 5:
                    raise
                await asyncio.sleep(min(20 * (attempt + 1), 90))
        predictions.append({
            "id": row["id"],
            "sentiment": result.sentiment,
            "emotional_state": result.emotional_state,
            "frustration_level": result.frustration_level,
            "satisfaction_trend": result.satisfaction_trend,
            "rationale": result.rationale,
        })
        prediction_path.parent.mkdir(parents=True, exist_ok=True)
        prediction_path.write_text(json.dumps({
            "status": "partial",
            "model": provider.model,
            "run_time_utc": datetime.now(timezone.utc).isoformat(),
            "predictions": predictions,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{row['id']}: inference complete ({result.sentiment})", flush=True)
    return predictions, provider.model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=ROOT / "data" / "evaluation" / "sentiment_dataset.json")
    parser.add_argument("--predictions", type=Path, default=ROOT / "data" / "evaluation" / "sentiment_model_predictions.json")
    parser.add_argument("--report", type=Path, default=ROOT / "docs" / "evaluation" / "sentiment_evaluation_report.md")
    parser.add_argument("--use-saved-predictions", action="store_true", help="Score existing predictions without another model call")
    parser.add_argument("--resume", action="store_true", help="Resume from IDs already present in the predictions file")
    parser.add_argument("--interval-seconds", type=float, default=15.0, help="Delay between real model requests")
    args = parser.parse_args()

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    rows = dataset["messages"]
    if len(rows) < 30:
        raise SystemExit(f"Dataset must contain at least 30 messages; found {len(rows)}")
    model_name = "configured Groq model"
    if args.resume and args.predictions.exists():
        saved = json.loads(args.predictions.read_text(encoding="utf-8"))
        predictions = saved.get("predictions", [])
        model_name = saved.get("model", model_name)
    elif args.use_saved_predictions:
        saved = json.loads(args.predictions.read_text(encoding="utf-8"))
        predictions = saved["predictions"]
        model_name = saved.get("model", model_name)
    else:
        predictions = []

    if not args.use_saved_predictions and len(predictions) < len(rows):
        predictions, model_name = asyncio.run(
            run_inference(rows, predictions, args.predictions, args.interval_seconds)
        )
        args.predictions.parent.mkdir(parents=True, exist_ok=True)
        args.predictions.write_text(json.dumps({
            "status": "complete",
            "model": model_name,
            "run_time_utc": datetime.now(timezone.utc).isoformat(),
            "predictions": predictions,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    labels_validated = (
        dataset.get("label_status") == "validated"
        and bool(dataset.get("reviewer"))
        and bool(dataset.get("review_date"))
        and all(row.get("label_review_status") == "reviewed" and row.get("gold_sentiment") in LABELS for row in rows)
    )
    saved_prediction_data = json.loads(args.predictions.read_text(encoding="utf-8"))
    prediction_ids = {row["id"] for row in predictions}
    message_ids = {row["id"] for row in rows}
    metrics = score_predictions(rows, predictions) if labels_validated and prediction_ids == message_ids else None
    report = [
        "# Milestone 2 Sentiment Evaluation",
        "",
        f"- Inference run (UTC): {saved_prediction_data.get('run_time_utc', 'see saved prediction artifact')}",
        f"- Model: {model_name}",
        f"- Candidate messages: {len(rows)}",
        f"- Human label status: {dataset.get('label_status', 'missing')}",
        f"- Human reviewer recorded: {'yes' if dataset.get('reviewer') else 'no'}",
        "",
    ]
    if metrics is None:
        report.extend([
            "## Metrics",
            "",
            "BLOCKED: accuracy, precision, recall, and F1 are not reported because complete human-validated gold labels and predictions for every message are required.",
            "",
            "The saved model outputs are predictions only; they are not ground truth.",
            "",
            "## Required human action",
            "",
            "Review every message in the dataset, assign one allowed gold sentiment label, set each label_review_status to `reviewed`, and record reviewer and review_date after review. Then rerun with `--use-saved-predictions` to calculate metrics and individual failures.",
        ])
    else:
        report.extend([
            "## Aggregate metrics",
            "",
            f"- Scored messages: {metrics['count']}",
            f"- Accuracy: {metrics['accuracy']:.4f}",
            f"- Macro precision: {metrics['macro_precision']:.4f}",
            f"- Macro recall: {metrics['macro_recall']:.4f}",
            f"- Macro F1: {metrics['macro_f1']:.4f}",
            "",
            "| Sentiment | Precision | Recall | F1 | Support |",
            "|---|---:|---:|---:|---:|",
        ])
        for label in LABELS:
            item = metrics["per_class"][label]
            report.append(f"| {label} | {item['precision']:.4f} | {item['recall']:.4f} | {item['f1']:.4f} | {item['support']} |")
        report.extend(["", "## Individual failures", ""])
        if metrics["failures"]:
            report.extend(f"- `{row['id']}`: expected `{row['gold']}`, predicted `{row['predicted']}`." for row in metrics["failures"])
        else:
            report.append("No misclassified messages.")

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"messages={len(rows)} label_status={dataset.get('label_status')} metrics={'available' if metrics else 'blocked_pending_human_labels'}")
    print(f"predictions={args.predictions}")
    print(f"report={args.report}")


if __name__ == "__main__":
    main()
