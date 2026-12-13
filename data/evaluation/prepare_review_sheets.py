"""Create independent CSV annotation and simulator scoring sheets."""

import csv
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

if __package__:
    from .run_simulator import build_runs, load_plan
else:
    from run_simulator import build_runs, load_plan

EVALUATION_DIR = PROJECT_ROOT / "data" / "evaluation"
SENTIMENT_PATH = EVALUATION_DIR / "sentiment_test_set.jsonl"
OUTPUT_DIR = EVALUATION_DIR / "review_sheets"


def load_sentiment_cases() -> list[dict]:
    return [
        json.loads(line)
        for line in SENTIMENT_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    sentiment_fields = [
        "id",
        "split",
        "history_json",
        "current_message",
        "previous_frustration_levels",
        "intent",
        "emotion",
        "frustration_level_0_to_10",
        "satisfaction_trend",
        "notes",
    ]
    sentiment_rows = [
        {
            "id": case["id"],
            "split": case["split"],
            "history_json": json.dumps(case.get("history", []), ensure_ascii=False),
            "current_message": case["current_message"],
            "previous_frustration_levels": json.dumps(
                case.get("previous_frustration_levels", [])
            ),
            "intent": "",
            "emotion": "",
            "frustration_level_0_to_10": "",
            "satisfaction_trend": "",
            "notes": "",
        }
        for case in load_sentiment_cases()
    ]

    simulator_fields = [
        "run_id",
        "scenario_id",
        "scenario_title",
        "persona_id",
        "condition",
        "transcript_path",
        "completed_8_customer_turns",
        "scenario_consistency_1_to_5",
        "persona_consistency_1_to_5",
        "emotional_progression_1_to_5",
        "naturalness_1_to_5",
        "variety_1_to_5",
        "specific_evidence_or_notes",
    ]
    simulator_rows = [
        {
            "run_id": run["run_id"],
            "scenario_id": run["scenario"]["id"],
            "scenario_title": run["scenario"]["title"],
            "persona_id": run["persona"]["id"],
            "condition": run["condition"],
            "transcript_path": (
                f"data/evaluation/simulator_runs/{run['run_id']}.json"
            ),
            "completed_8_customer_turns": "",
            "scenario_consistency_1_to_5": "",
            "persona_consistency_1_to_5": "",
            "emotional_progression_1_to_5": "",
            "naturalness_1_to_5": "",
            "variety_1_to_5": "",
            "specific_evidence_or_notes": "",
        }
        for run in build_runs(load_plan())
    ]

    for reviewer in ("reviewer_1", "reviewer_2"):
        write_csv(
            OUTPUT_DIR / f"sentiment_{reviewer}.csv",
            sentiment_fields,
            sentiment_rows,
        )
        write_csv(
            OUTPUT_DIR / f"simulator_{reviewer}.csv",
            simulator_fields,
            simulator_rows,
        )
    print(f"Created 4 independent review sheets in {OUTPUT_DIR}")
    print(f"Sentiment cases per reviewer: {len(sentiment_rows)}")
    print(f"Simulator runs per reviewer: {len(simulator_rows)}")


if __name__ == "__main__":
    main()
