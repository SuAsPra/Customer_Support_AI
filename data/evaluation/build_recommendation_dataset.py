"""Build the normalized Milestone 2 retrieval acceptance dataset.

The 31 existing answerable questions are retained verbatim. Additional vague
and out-of-scope questions explicitly expect no evidence from the supplied KB.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "evaluation" / "recommendation_acceptance_questions.json"

EXTRA_QUESTIONS = [
    ("V001", "vague", "Can you help me with this?"),
    ("V002", "vague", "What should I do now?"),
    ("V003", "vague", "Why is this happening?"),
    ("V004", "vague", "Can this be fixed?"),
    ("V005", "vague", "How long does it take?"),
    ("U001", "unanswerable", "What time does the customer support office in Mumbai close on Sundays?"),
    ("U002", "unanswerable", "Does ShopNest provide car insurance for rented vehicles?"),
    ("U003", "unanswerable", "Can I schedule home installation of a ceiling fan?"),
    ("U004", "unanswerable", "Does the company sell tickets for international flights?"),
    ("U005", "unanswerable", "Can I get a replacement part for a product purchased from another retailer?"),
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_dataset():
    apex_questions = load_json(ROOT / "data" / "evaluation" / "test_questions.json")
    shopnest_questions = load_json(ROOT / "sample_kb" / "retrieval_test_set.json")
    normalized = []

    for row in apex_questions:
        normalized.append({
            "id": f"AG-{row['id']}",
            "question": row["customer_question"],
            "category": "answerable_specific",
            "product_domain": "ecommerce",
            "expected_outcome": "source",
            "expected_source": row["expected_document"],
            "expected_section": row["expected_section"],
            "expected_keywords": row.get("expected_keywords", []),
        })

    for row in shopnest_questions:
        normalized.append({
            "id": f"SN-{int(row['id']):03d}",
            "question": row["question"],
            "category": "answerable_specific",
            "product_domain": "ecommerce",
            "expected_outcome": "source",
            "expected_source": row["expected_document"],
            "expected_section": row["expected_section"],
            "expected_keywords": [],
        })

    for question_id, category, question in EXTRA_QUESTIONS:
        normalized.append({
            "id": question_id,
            "question": question,
            "category": category,
            "product_domain": "ecommerce",
            "expected_outcome": "no_evidence",
            "expected_source": None,
            "expected_section": None,
            "expected_keywords": [],
        })

    return {
        "dataset_name": "Milestone 2 knowledge recommendation acceptance",
        "dataset_version": 1,
        "notes": (
            "Retains all 31 existing specific questions. The additional vague and "
            "unanswerable cases expect the current KB to return no evidence at the "
            "configured threshold. Review failures against the KB before changing labels."
        ),
        "question_count": len(normalized),
        "questions": normalized,
    }


if __name__ == "__main__":
    dataset = build_dataset()
    OUTPUT.write_text(json.dumps(dataset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {dataset['question_count']} questions to {OUTPUT.relative_to(ROOT)}")
