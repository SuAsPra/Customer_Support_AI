"""Milestone 2: evaluate source/section retrieval and no-answer behavior."""

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models import Base
from app.core.config import get_settings
from app.services.agents.llm import LLMClient, load_prompt
from app.schemas.agents import SearchQueryRewrite
from app.services.rag.chunker import TextChunker
from app.services.rag.embedder import get_embedding_service
from app.services.rag.pipeline import RAGPipeline
from app.services.rag.retriever import KnowledgeRetriever
from app.services.rag.vector_store import VectorStore


def normalize_section(section: str | None) -> str:
    import re

    normalized = (section or "").lower().strip()
    return re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", normalized).strip()


def section_matches(expected: str | None, actual: str | None) -> bool:
    expected_normalized = normalize_section(expected)
    actual_normalized = normalize_section(actual)
    return bool(
        expected_normalized
        and actual_normalized
        and (
            expected_normalized in actual_normalized
            or actual_normalized in expected_normalized
        )
    )


def build_context_query(question: dict[str, Any]) -> str:
    history = question.get("conversation_history", [])
    if isinstance(history, str):
        history_text = history
    else:
        history_text = " ".join(
            item if isinstance(item, str) else f"{item.get('sender', 'customer')}: {item.get('text', '')}"
            for item in history
        )
    parts = [
        "ApexGear customer support",
        question.get("scenario", ""),
        history_text,
        "Customer: " + question["customer_question"],
    ]
    return " ".join(part.strip() for part in parts if part and part.strip())


async def query_for_mode(
    question: dict[str, Any],
    mode: str,
    llm_client: LLMClient,
    rewrite_prompt: str,
) -> str:
    if mode == "latest":
        return question["customer_question"]
    context_query = build_context_query(question)
    if mode == "context":
        return context_query
    rewritten = await llm_client.complete_json(
        agent_name="retrieval_evaluation_query_rewrite",
        system_prompt=rewrite_prompt,
        user_payload={
            "task": "rewrite_query",
            "conversation_context": context_query,
        },
        response_model=SearchQueryRewrite,
        temperature=0.1,
    )
    return rewritten.query.strip()


def summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [case for case in cases if case["answerable"]]
    unanswerable = [case for case in cases if not case["answerable"]]
    source_hits = sum(case["source_hit_at_k"] for case in answerable)
    section_hits = sum(case["section_hit_at_k"] for case in answerable)
    no_answer_hits = sum(case["correct_no_match"] for case in unanswerable)
    keyword_cases = [case for case in answerable if case["keyword_coverage"] is not None]
    keyword_hits = sum(case["keyword_coverage"] for case in keyword_cases)
    return {
        "question_count": len(cases),
        "answerable_count": len(answerable),
        "unanswerable_count": len(unanswerable),
        "source_hit_at_k": source_hits / len(answerable) if answerable else None,
        "section_hit_at_k": section_hits / len(answerable) if answerable else None,
        "no_answer_accuracy": no_answer_hits / len(unanswerable) if unanswerable else None,
        "false_positive_unanswerable": len(unanswerable) - no_answer_hits,
        "keyword_coverage": keyword_hits / len(keyword_cases) if keyword_cases else None,
        "mean_retrieval_ms": (
            sum(case["retrieval_ms"] for case in cases) / len(cases) if cases else None
        ),
    }


async def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    evaluation_dir = PROJECT_ROOT / "data" / "evaluation"
    questions_path = evaluation_dir / "test_questions.json"
    questions = json.loads(questions_path.read_text(encoding="utf-8"))
    sample_docs_dir = PROJECT_ROOT / "data" / "sample_docs"
    sample_files = [
        "returns_and_refunds_policy.pdf",
        "hardware_troubleshooting_guide.pdf",
        "shipping_and_delivery_policy.pdf",
        "billing_and_warranty_faq.pdf",
    ]
    for filename in sample_files:
        if not (sample_docs_dir / filename).is_file():
            raise FileNotFoundError(
                f"Missing {filename}; generate the sample PDFs before running the evaluation."
            )

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    embedding_service = get_embedding_service()
    settings = get_settings()
    chunk_size = args.chunk_size or settings.CHUNK_SIZE_TOKENS
    chunker = TextChunker(
        target_chunk_size=chunk_size,
        chunk_overlap=settings.CHUNK_OVERLAP_TOKENS,
        max_chunk_tokens=settings.MAX_CHUNK_TOKENS,
        tokenizer=embedding_service.tokenizer,
    )
    llm_client = LLMClient()
    rewrite_prompt = load_prompt("knowledge_recommendation.md")

    try:
        temporary_directory = tempfile.TemporaryDirectory(prefix="m2_retrieval_eval_")
        vector_store = None
        try:
            vector_store = VectorStore(
                persist_directory=temporary_directory.name,
                collection_name="m2_retrieval_eval",
            )
            pipeline = RAGPipeline(
                vector_store=vector_store,
                embedding_service=embedding_service,
                chunker=chunker,
            )
            print("Indexing the four ApexGear evaluation PDFs in an isolated temporary index...")
            for filename in sample_files:
                document = pipeline.ingest_document(
                    db=db,
                    file_bytes=(sample_docs_dir / filename).read_bytes(),
                    filename=filename,
                    doc_type="pdf",
                    product_domain="ecommerce",
                    force_reindex=True,
                )
                if document.status != "indexed":
                    raise RuntimeError(f"Indexing {filename} ended with status {document.status}.")
                print(f"  {filename}: {document.chunk_count} chunks")

            retriever = KnowledgeRetriever(
                vector_store=vector_store,
                embedding_service=embedding_service,
            )
            cases = []
            print(
                f"Evaluating {len(questions)} cases: mode={args.mode}, "
                f"top_k={args.top_k}, threshold={args.threshold:.2f}"
            )
            for question in questions:
                query = await query_for_mode(
                    question,
                    args.mode,
                    llm_client,
                    rewrite_prompt,
                )
                started = time.perf_counter()
                response = retriever.retrieve(
                    query=query,
                    db=db,
                    product_domain="ecommerce",
                    top_k=args.top_k,
                    score_threshold=args.threshold,
                )
                retrieval_ms = (time.perf_counter() - started) * 1000
                expected_document = question.get("expected_document")
                answerable = question.get("answerable", expected_document is not None)
                source_hit = bool(
                    answerable
                    and any(
                        result.source_filename.casefold() == expected_document.casefold()
                        for result in response.results
                    )
                )
                section_hit = bool(
                    answerable
                    and any(
                        result.source_filename.casefold() == expected_document.casefold()
                        and section_matches(question.get("expected_section"), result.section)
                        for result in response.results
                    )
                )
                expected_keywords = [
                    keyword.casefold() for keyword in question.get("expected_keywords", [])
                ]
                retrieved_text = " ".join(result.text.casefold() for result in response.results)
                keyword_coverage = (
                    any(keyword in retrieved_text for keyword in expected_keywords)
                    if expected_keywords
                    else None
                )
                correct_no_match = not response.has_relevant_evidence if not answerable else False
                cases.append(
                    {
                        "id": question["id"],
                        "scenario": question.get("scenario"),
                        "answerable": answerable,
                        "query": query,
                        "expected_document": expected_document,
                        "expected_section": question.get("expected_section"),
                        "source_hit_at_k": source_hit,
                        "section_hit_at_k": section_hit,
                        "correct_no_match": correct_no_match,
                        "keyword_coverage": keyword_coverage,
                        "retrieval_ms": round(retrieval_ms, 2),
                        "results": [
                            {
                                "rank": result.rank,
                                "source": result.source_filename,
                                "section": result.section,
                                "score": result.relevance_score,
                            }
                            for result in response.results
                        ],
                    }
                )

            result = {
                "dataset": str(questions_path.relative_to(PROJECT_ROOT)),
                "query_mode": args.mode,
                "top_k": args.top_k,
                "chunk_size_tokens": chunk_size,
                "score_threshold": args.threshold,
                "metrics": summarize_cases(cases),
                "cases": cases,
            }
        finally:
            if vector_store is not None:
                close_client = getattr(vector_store.client, "close", None)
                if callable(close_client):
                    close_client()
            temporary_directory.cleanup()
    finally:
        db.close()
        engine.dispose()

    threshold_tag = f"{args.threshold:.2f}".replace(".", "")
    output_path = Path(args.output) if args.output else (
        evaluation_dir
        / f"retrieval_results_{args.mode}_top{args.top_k}_chunk{chunk_size}_thr{threshold_tag}.json"
    )
    if not output_path.is_absolute():
        output_path = PROJECT_ROOT / output_path
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["metrics"], indent=2))
    print(f"Detailed results: {output_path}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("latest", "context", "rewrite"),
        default="context",
        help="latest ignores history; context includes it; rewrite uses one LLM call per case.",
    )
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--chunk-size", type=int)
    parser.add_argument("--threshold", type=float, default=0.35)
    parser.add_argument("--output", help="Optional JSON result path.")
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top-k must be at least 1")
    if args.chunk_size is not None and args.chunk_size <= get_settings().CHUNK_OVERLAP_TOKENS:
        parser.error("--chunk-size must be greater than the configured chunk overlap")
    if not 0 <= args.threshold <= 1:
        parser.error("--threshold must be between 0 and 1")
    asyncio.run(evaluate(args))


if __name__ == "__main__":
    main()
