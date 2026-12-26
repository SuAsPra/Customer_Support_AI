"""Run the recommendation acceptance set against isolated SQLite and ChromaDB."""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def normalize(value):
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in (value or "")).split())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        type=Path,
        default=ROOT / "data" / "evaluation" / "recommendation_acceptance_questions.json",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "docs" / "evaluation" / "recommendation_evaluation_report.md",
    )
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--threshold", type=float, default=0.35)
    args = parser.parse_args()

    from app.models.base import Base
    import app.models.kb  # register KB tables
    import app.models.session  # register related tables
    from app.services.rag.embedder import get_embedding_service
    from app.services.rag.pipeline import RAGPipeline
    from app.services.rag.retriever import KnowledgeRetriever
    from app.services.rag.vector_store import VectorStore

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    questions = dataset["questions"]
    if len(questions) < 30:
        raise SystemExit(f"Dataset must contain at least 30 questions; found {len(questions)}")

    outcomes = []
    with tempfile.TemporaryDirectory(prefix="milestone2_recommendation_eval_") as temp_dir:
        db_path = Path(temp_dir) / "evaluation.sqlite"
        engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
        vector_store = VectorStore(
            persist_directory=str(Path(temp_dir) / "chroma"),
            collection_name="milestone2_recommendation_eval",
        )
        embedding_service = get_embedding_service()
        pipeline = RAGPipeline(vector_store=vector_store, embedding_service=embedding_service)

        source_paths = sorted((ROOT / "data" / "sample_docs").glob("*.pdf"))
        source_paths.extend(sorted((ROOT / "sample_kb" / "shopnest").glob("*.md")))
        if not source_paths:
            raise SystemExit("No evaluation KB documents found.")
        for source in source_paths:
            doc_type = source.suffix.lower().lstrip(".")
            pipeline.ingest_document(
                db=db,
                file_bytes=source.read_bytes(),
                filename=source.name,
                doc_type=doc_type,
                product_domain="ecommerce",
                force_reindex=True,
            )

        retriever = KnowledgeRetriever(
            vector_store=vector_store,
            embedding_service=embedding_service,
            default_top_k=args.top_k,
            default_threshold=args.threshold,
        )
        for question in questions:
            response = retriever.retrieve(
                query=question["question"],
                db=db,
                product_domain=question.get("product_domain"),
                top_k=args.top_k,
                score_threshold=args.threshold,
            )
            found = response.results
            expected_outcome = question["expected_outcome"]
            if expected_outcome == "no_evidence":
                passed = not response.has_relevant_evidence
                source_hit = False
                section_hit = False
            else:
                expected_source = question["expected_source"]
                matching_source = [r for r in found if r.source_filename == expected_source]
                expected_section = normalize(question.get("expected_section"))
                section_hit = any(
                    expected_section in normalize(r.section)
                    or normalize(r.section) in expected_section
                    for r in matching_source
                )
                source_hit = bool(matching_source)
                passed = source_hit

            top_result = found[0] if found else None
            outcomes.append({
                "id": question["id"],
                "category": question["category"],
                "expected_outcome": expected_outcome,
                "expected_source": question.get("expected_source"),
                "expected_section": question.get("expected_section"),
                "has_relevant_evidence": response.has_relevant_evidence,
                "source_hit_at_k": source_hit,
                "section_hit_at_k": section_hit,
                "passed": passed,
                "top_source": top_result.source_filename if top_result else None,
                "top_section": top_result.section if top_result else None,
                "top_score": round(top_result.relevance_score, 4) if top_result else None,
                "result_count": len(found),
            })

        db.close()
        engine.dispose()
        vector_store.client.close()

    categories = sorted({row["category"] for row in outcomes})
    category_totals = {
        category: {
            "total": sum(row["category"] == category for row in outcomes),
            "passed": sum(row["category"] == category and row["passed"] for row in outcomes),
        }
        for category in categories
    }
    specific = [r for r in outcomes if r["expected_outcome"] == "source"]
    no_evidence = [r for r in outcomes if r["expected_outcome"] == "no_evidence"]
    source_hits = sum(r["source_hit_at_k"] for r in specific)
    section_hits = sum(r["section_hit_at_k"] for r in specific)
    correct_no_evidence = sum(not r["has_relevant_evidence"] for r in no_evidence)
    total = len(outcomes)

    lines = [
        "# Milestone 2 Knowledge Recommendation Evaluation",
        "",
        f"- Run time (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"- Dataset: `{args.dataset.relative_to(ROOT) if args.dataset.is_relative_to(ROOT) else args.dataset}`",
        f"- Questions: {total}",
        f"- Indexed documents: {len(source_paths)} (ApexGear PDFs and ShopNest Markdown)",
        f"- top_k: {args.top_k}; similarity threshold: {args.threshold:.2f}",
        "- SQLite and ChromaDB: temporary isolated directories, removed after the run",
        "",
        "## Results",
        "",
        f"- Overall expected-outcome accuracy: {sum(r['passed'] for r in outcomes)}/{total} ({sum(r['passed'] for r in outcomes) / total:.1%})",
        f"- Specific source hit@{args.top_k}: {source_hits}/{len(specific)} ({source_hits / len(specific):.1%})",
        f"- Specific section hit@{args.top_k}: {section_hits}/{len(specific)} ({section_hits / len(specific):.1%})",
        f"- Vague/unanswerable no-evidence accuracy: {correct_no_evidence}/{len(no_evidence)} ({correct_no_evidence / len(no_evidence):.1%})",
        "",
        "| Category | Passed | Total |",
        "|---|---:|---:|",
    ]
    for category, counts in category_totals.items():
        lines.append(f"| {category} | {counts['passed']} | {counts['total']} |")
    lines.extend(["", "## Individual results", "", "| ID | Category | Pass | Expected | Top source / section | Score |", "|---|---|---:|---|---|---:|"])
    for row in outcomes:
        expected = row["expected_source"] or "no evidence"
        top = "no evidence" if not row["top_source"] else f"{row['top_source']} / {row['top_section']}"
        score = "-" if row["top_score"] is None else f"{row['top_score']:.4f}"
        lines.append(f"| {row['id']} | {row['category']} | {'yes' if row['passed'] else 'no'} | {expected} | {top} | {score} |")
    failures = [r for r in outcomes if not r["passed"]]
    lines.extend(["", "## Failures", ""])
    if failures:
        for row in failures:
            actual = row["top_source"] or "no evidence"
            lines.append(f"- `{row['id']}` ({row['category']}): expected `{row['expected_source'] or 'no evidence'}`, top result was `{actual}`.")
    else:
        lines.append("No expected-outcome failures.")
    lines.extend([
        "",
        "## Interpretation limits",
        "",
        "This is a fixed local benchmark over the bundled sample KBs. Results measure retrieval against the supplied expected sources and sections; they do not establish general customer-support quality.",
        "",
    ])
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"questions={total} passed={sum(r['passed'] for r in outcomes)} failures={len(failures)}")
    print(f"report={args.report}")


if __name__ == "__main__":
    main()
