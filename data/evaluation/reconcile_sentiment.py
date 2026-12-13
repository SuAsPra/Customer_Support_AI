"""Reconcile independent sentiment annotations without silently resolving disagreements."""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DIR = PROJECT_ROOT / "data" / "evaluation"
sys.path.insert(0, str(PROJECT_ROOT))

if __package__:
    from .evaluate_sentiment import load_cases
else:
    from evaluate_sentiment import load_cases


FIELD_MAP = {
    "intent": "intent",
    "emotion": "emotion",
    "frustration_level": "frustration_level_0_to_10",
    "satisfaction_trend": "satisfaction_trend",
}
ALLOWED = {
    "intent": {
        "billing_issue",
        "refund_request",
        "refund_status",
        "delivery_delay",
        "technical_problem",
        "account_access",
        "cancellation",
        "complaint",
        "general_inquiry",
        "other",
    },
    "emotion": {"calm", "confused", "worried", "frustrated", "angry", "satisfied"},
    "satisfaction_trend": {"improving", "stable", "declining"},
}


def read_annotations(path: Path) -> dict[str, dict[str, Any]]:
    annotations = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            case_id = row["id"].strip()
            if not case_id or case_id in annotations:
                raise ValueError(f"{path}: blank or duplicate annotation ID {case_id!r}.")
            labels: dict[str, Any] = {}
            for label_field, csv_field in FIELD_MAP.items():
                raw_value = row[csv_field].strip()
                if label_field == "frustration_level":
                    try:
                        value = int(raw_value)
                    except ValueError as error:
                        raise ValueError(
                            f"{path}: {case_id} needs an integer frustration score from 0 to 10."
                        ) from error
                    if not 0 <= value <= 10:
                        raise ValueError(f"{path}: {case_id} frustration score must be 0-10.")
                else:
                    value = raw_value
                    if value not in ALLOWED[label_field]:
                        raise ValueError(
                            f"{path}: invalid {label_field} {value!r} for {case_id}."
                        )
                labels[label_field] = value
            annotations[case_id] = labels
    return annotations


def read_adjudications(path: Path | None) -> dict[tuple[str, str], tuple[Any, str]]:
    if path is None:
        return {}
    decisions = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            case_id = row["id"].strip()
            field = row["field"].strip()
            raw_value = row["adjudicated_value"].strip()
            rationale = row["rationale"].strip()
            if field not in FIELD_MAP or not rationale:
                raise ValueError(f"{path}: invalid field or missing rationale for {case_id}.")
            if field == "frustration_level":
                try:
                    value = int(raw_value)
                except ValueError as error:
                    raise ValueError(
                        f"{path}: {case_id} frustration adjudication must be 0-10."
                    ) from error
                if not 0 <= value <= 10:
                    raise ValueError(f"{path}: {case_id} frustration adjudication must be 0-10.")
            else:
                value = raw_value
                if value not in ALLOWED[field]:
                    raise ValueError(
                        f"{path}: invalid adjudicated {field} {value!r} for {case_id}."
                    )
            key = (case_id, field)
            if key in decisions:
                raise ValueError(f"{path}: duplicate adjudication for {case_id} {field}.")
            decisions[key] = (value, rationale)
    return decisions


def write_disagreement_template(path: Path, disagreements: list[dict[str, Any]]) -> None:
    fields = [
        "id",
        "field",
        "reviewer_1",
        "reviewer_2",
        "adjudicated_value",
        "rationale",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(disagreements)


def reconcile(args: argparse.Namespace) -> Path | None:
    def resolve_path(value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else PROJECT_ROOT / path

    source_path = resolve_path(args.dataset)
    cases = load_cases(source_path)
    reviewer_1 = read_annotations(resolve_path(args.reviewer_1))
    reviewer_2 = read_annotations(resolve_path(args.reviewer_2))
    expected_ids = {case["id"] for case in cases}
    if set(reviewer_1) != expected_ids or set(reviewer_2) != expected_ids:
        raise ValueError("Both reviewer CSVs must contain every dataset ID exactly once.")
    adjudications = read_adjudications(
        resolve_path(args.adjudication_csv) if args.adjudication_csv else None
    )

    disagreements = []
    for case_id in sorted(expected_ids):
        for field in FIELD_MAP:
            left = reviewer_1[case_id][field]
            right = reviewer_2[case_id][field]
            if left != right and (case_id, field) not in adjudications:
                disagreements.append(
                    {
                        "id": case_id,
                        "field": field,
                        "reviewer_1": left,
                        "reviewer_2": right,
                        "adjudicated_value": "",
                        "rationale": "",
                    }
                )
    if disagreements:
        template_path = resolve_path(args.adjudication_template)
        write_disagreement_template(template_path, disagreements)
        print(
            f"{len(disagreements)} disagreements need a human decision. "
            f"Complete {template_path} and rerun with --adjudication-csv."
        )
        return None

    for key in adjudications:
        if reviewer_1[key[0]][key[1]] == reviewer_2[key[0]][key[1]]:
            raise ValueError(f"Unneeded adjudication supplied for agreed label {key[0]} {key[1]}.")
        if key[0] not in expected_ids or key[1] not in FIELD_MAP:
            raise ValueError(f"Unexpected adjudication entry: {key[0]} {key[1]}.")
    for case in cases:
        case_id = case["id"]
        labels = {}
        for field in FIELD_MAP:
            key = (case_id, field)
            if reviewer_1[case_id][field] == reviewer_2[case_id][field]:
                labels[field] = reviewer_1[case_id][field]
            else:
                labels[field] = adjudications[key][0]
        case["review_annotations"] = {
            "reviewer_1": reviewer_1[case_id],
            "reviewer_2": reviewer_2[case_id],
        }
        case["adjudicated_labels"] = labels

    output_path = resolve_path(args.output)
    output_path.write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases),
        encoding="utf-8",
    )
    print(f"Adjudicated dataset written to {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        default="data/evaluation/sentiment_test_set.jsonl",
    )
    parser.add_argument(
        "--reviewer-1",
        default="data/evaluation/review_sheets/sentiment_reviewer_1.csv",
    )
    parser.add_argument(
        "--reviewer-2",
        default="data/evaluation/review_sheets/sentiment_reviewer_2.csv",
    )
    parser.add_argument("--adjudication-csv")
    parser.add_argument(
        "--adjudication-template",
        default="data/evaluation/review_sheets/sentiment_adjudication.csv",
    )
    parser.add_argument(
        "--output",
        default="data/evaluation/sentiment_test_set_reviewed.jsonl",
    )
    args = parser.parse_args()
    result = reconcile(args)
    if result is None:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
