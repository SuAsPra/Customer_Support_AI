"""Run the sentiment agent against adjudicated labels or an explicitly provisional draft."""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services.agents.sentiment import IntentSentimentAgent


FIELDS = ("intent", "emotion", "satisfaction_trend")


class EvaluationSetupError(ValueError):
    """Raised when the requested label reference set is not ready."""


def load_cases(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    totals = len(results)
    field_metrics = {
        field: {
            "correct": sum(item["prediction"][field] == item["reference"][field] for item in results),
            "total": totals,
            "accuracy": (
                sum(item["prediction"][field] == item["reference"][field] for item in results)
                / totals
                if totals
                else None
            ),
        }
        for field in FIELDS
    }
    absolute_errors = [
        abs(item["prediction"]["frustration_level"] - item["reference"]["frustration_level"])
        for item in results
    ]
    return {
        "message_count": totals,
        "field_metrics": field_metrics,
        "frustration_mae": sum(absolute_errors) / totals if totals else None,
        "frustration_within_one_point": (
            sum(error <= 1 for error in absolute_errors) / totals if totals else None
        ),
    }


async def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    dataset_path = Path(args.dataset)
    if not dataset_path.is_absolute():
        dataset_path = PROJECT_ROOT / dataset_path
    all_cases = load_cases(dataset_path)
    cases = [
        case for case in all_cases
        if args.split == "all" or case["split"] == args.split
    ]
    if args.limit is not None:
        cases = cases[:args.limit]
    reference_key = "draft_labels" if args.use_draft_labels else "adjudicated_labels"
    missing = [case["id"] for case in cases if not case.get(reference_key)]
    if missing:
        label_source = (
            "draft labels (explicitly requested)" if args.use_draft_labels
            else "adjudicated labels"
        )
        raise EvaluationSetupError(
            f"{len(missing)} selected cases do not have {label_source}: "
            + ", ".join(missing)
            + ". Complete both reviewer sheets and adjudicate labels first, or rerun "
            "with --use-draft-labels for a provisional smoke evaluation."
        )

    agent = IntentSentimentAgent()
    results = []
    for index, case in enumerate(cases, start=1):
        started = time.perf_counter()
        prediction = await agent.analyze(
            current_message=case["current_message"],
            history=case.get("history", []),
            previous_frustration_levels=case.get("previous_frustration_levels", []),
            product_context="ApexGear customer support",
        )
        results.append(
            {
                "id": case["id"],
                "split": case["split"],
                "reference": case[reference_key],
                "prediction": prediction.model_dump(),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        )
        print(f"Completed {index}/{len(cases)}: {case['id']}")

    reference_status = "provisional_draft" if args.use_draft_labels else "adjudicated"
    result = {
        "dataset": str(dataset_path.relative_to(PROJECT_ROOT)),
        "split": args.split,
        "reference_status": reference_status,
        "prompt_tuning_allowed": args.split == "tuning",
        "metrics": summarize(results),
        "results": results,
    }
    output_path = Path(args.output) if args.output else (
        PROJECT_ROOT
        / "data"
        / "evaluation"
        / f"sentiment_results_{args.split}_{reference_status}.json"
    )
    if not output_path.is_absolute():
        output_path = PROJECT_ROOT / output_path
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["metrics"], indent=2))
    print(f"Reference status: {reference_status}")
    print(f"Detailed results: {output_path}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("tuning", "held_out", "all"), default="held_out")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--dataset",
        default="data/evaluation/sentiment_test_set.jsonl",
        help="JSONL test-set path; use the reconciled file for final evaluation.",
    )
    parser.add_argument(
        "--use-draft-labels",
        action="store_true",
        help="Use unreviewed draft labels for a smoke run; metrics are not final accuracy.",
    )
    parser.add_argument("--output", help="Optional JSON result path.")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    try:
        asyncio.run(evaluate(args))
    except EvaluationSetupError as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")


if __name__ == "__main__":
    main()
