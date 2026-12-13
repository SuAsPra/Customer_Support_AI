"""
Milestone 1 retrieval metrics: Top-1/Top-4 source and section recall, MRR, and keyword coverage.
Unanswerable Milestone 2 cases are excluded; use evaluate_retrieval_m2.py for M2 metrics.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.database import SessionLocal, init_db
from app.services.rag.pipeline import RAGPipeline
from app.services.rag.retriever import KnowledgeRetriever


def run_evaluation():
    print("=" * 80)
    print("RAG PIPELINE RETRIEVAL EVALUATION - MILESTONE 1")
    print("=" * 80)

    init_db()
    db = SessionLocal()
    pipeline = RAGPipeline()
    retriever = KnowledgeRetriever()
    sample_docs_dir = PROJECT_ROOT / "data" / "sample_docs"
    sample_files = [
        "returns_and_refunds_policy.pdf",
        "hardware_troubleshooting_guide.pdf",
        "shipping_and_delivery_policy.pdf",
        "billing_and_warranty_faq.pdf",
    ]

    print("\n[Step 1] Ingesting sample knowledge base documents...")
    for filename in sample_files:
        filepath = sample_docs_dir / filename
        if not filepath.exists():
            raise FileNotFoundError(
                f"Sample file '{filepath}' not found. Generate the sample PDFs first."
            )
        doc = pipeline.ingest_document(
            db=db,
            file_bytes=filepath.read_bytes(),
            filename=filename,
            doc_type="pdf",
            product_domain="ecommerce",
            force_reindex=True,
        )
        print(f"  {filename:<36} -> Status: {doc.status:<8} Chunks: {doc.chunk_count}")

    test_file = PROJECT_ROOT / "data" / "evaluation" / "test_questions.json"
    questions = json.loads(test_file.read_text(encoding="utf-8"))
    legacy_question_ids = {f"Q{number:02d}" for number in range(1, 17)}
    questions = [
        question for question in questions
        if question["id"] in legacy_question_ids
        and question.get("answerable", question.get("expected_document") is not None)
    ]
    print(f"\n[Step 2] Evaluating {len(questions)} answerable customer questions...")

    top1_doc_hits = 0
    top4_doc_hits = 0
    top1_sec_hits = 0
    top4_sec_hits = 0
    keyword_hits = 0
    reciprocal_ranks = []
    scores = []

    print("-" * 80)
    print(f"{'ID':<4} | {'Expected Doc':<30} | {'Top-1 Retr Doc':<30} | {'Score':<6} | {'Doc Hit':<7} | {'Sec Hit'}")
    print("-" * 80)

    for question in questions:
        q_id = question["id"]
        query_text = question["customer_question"]
        expected_doc = question["expected_document"]
        expected_sec = (question.get("expected_section") or "").lower()
        expected_kws = [kw.lower() for kw in question.get("expected_keywords", [])]

        response = retriever.retrieve(
            query=query_text,
            db=db,
            product_domain="ecommerce",
            top_k=4,
            score_threshold=0.30,
        )
        results = response.results
        top1_doc = results[0].source_filename if results else "None"
        top1_sec = (results[0].section or "").lower() if results else ""
        top1_score = results[0].relevance_score if results else 0.0
        is_top1_doc_match = top1_doc == expected_doc
        is_top4_doc_match = any(result.source_filename == expected_doc for result in results)

        sec_clean = expected_sec.split(". ", 1)[-1].strip()
        is_top1_sec_match = bool(
            sec_clean
            and top1_sec
            and (sec_clean in top1_sec or top1_sec in expected_sec)
        )
        is_top4_sec_match = False
        for result in results:
            actual_section = (result.section or "").lower()
            if sec_clean and actual_section and (
                sec_clean in actual_section or actual_section in expected_sec
            ):
                is_top4_sec_match = True
                break

        all_retrieved_text = " ".join(result.text.lower() for result in results)
        if expected_kws and any(keyword in all_retrieved_text for keyword in expected_kws):
            keyword_hits += 1

        rank_for_section = next(
            (
                index
                for index, result in enumerate(results, start=1)
                if result.source_filename == expected_doc
                and sec_clean
                and (
                    sec_clean in (result.section or "").lower()
                    or (result.section or "").lower() in expected_sec
                )
            ),
            0,
        )
        reciprocal_ranks.append(1.0 / rank_for_section if rank_for_section else 0.0)
        top1_doc_hits += int(is_top1_doc_match)
        top4_doc_hits += int(is_top4_doc_match)
        top1_sec_hits += int(is_top1_sec_match)
        top4_sec_hits += int(is_top4_sec_match)
        if results:
            scores.append(top1_score)

        print(
            f"{q_id:<4} | {expected_doc[:30]:<30} | {top1_doc[:30]:<30} | "
            f"{top1_score:<6.3f} | {('Y' if is_top1_doc_match else 'N'):<7} | "
            f"{('Y' if is_top1_sec_match else 'N')}"
        )

    total = len(questions)
    def ratio(count: int) -> float:
        return (count / total) * 100 if total else 0.0
    top1_doc_acc = ratio(top1_doc_hits)
    top4_doc_rec = ratio(top4_doc_hits)
    top1_sec_acc = ratio(top1_sec_hits)
    top4_sec_rec = ratio(top4_sec_hits)
    kw_rate = ratio(keyword_hits)
    mrr = sum(reciprocal_ranks) / total if total else 0.0
    avg_score = sum(scores) / len(scores) if scores else 0.0

    print("=" * 80)
    print("EVALUATION RESULTS SUMMARY")
    print("=" * 80)
    print(f"Answerable Test Questions:   {total}")
    print(f"Top-1 Document Accuracy:     {top1_doc_acc:.1f}% ({top1_doc_hits}/{total})")
    print(f"Top-4 Document Recall:       {top4_doc_rec:.1f}% ({top4_doc_hits}/{total})")
    print(f"Top-1 Section Accuracy:      {top1_sec_acc:.1f}% ({top1_sec_hits}/{total})")
    print(f"Top-4 Section Recall:        {top4_sec_rec:.1f}% ({top4_sec_hits}/{total})")
    print(f"Keyword Coverage Rate:       {kw_rate:.1f}% ({keyword_hits}/{total})")
    print(f"Mean Reciprocal Rank (MRR):  {mrr:.3f}")
    print(f"Average Top-1 Score:         {avg_score:.3f}")
    print("=" * 80)

    db.close()
    return {
        "top1_doc_acc": top1_doc_acc,
        "top4_doc_rec": top4_doc_rec,
        "top1_sec_acc": top1_sec_acc,
        "top4_sec_rec": top4_sec_rec,
        "mrr": mrr,
        "avg_score": avg_score,
    }


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run_evaluation()
