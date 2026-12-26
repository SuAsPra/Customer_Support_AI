import json
import logging
import time
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session
from app.models.kb import KBChunk, Recommendation
from app.models.session import AgentRun
from app.schemas.kb import ChunkResult, RetrievalResponse
from app.schemas.recommendation import (
    KnowledgeRecommendationInput,
    KnowledgeRecommendationOutput,
    RecommendedKnowledgeItem,
)
from app.services.rag.retriever import KnowledgeRetriever, RetrievalError

logger = logging.getLogger("support_coach.agents.knowledge_recommendation")


class KnowledgeRecommendationAgent:
    """
    Retrieves, ranks, and formats grounded knowledge-base articles/chunks
    for a customer turn using the existing RAG KnowledgeRetriever.
    Never uses an LLM to fabricate policies or unsupported answers.
    """

    def __init__(self, retriever: Optional[KnowledgeRetriever] = None):
        self._retriever = retriever

    def _resolve_retriever(self) -> KnowledgeRetriever:
        if self._retriever is not None:
            return self._retriever
        return KnowledgeRetriever()

    @staticmethod
    def build_retrieval_query(customer_message: str, intent: Optional[str] = None) -> str:
        """Builds a focused semantic search query from customer message and classified intent."""
        clean_message = customer_message.strip()
        if not intent:
            return clean_message
        clean_intent = intent.strip()
        if not clean_intent or clean_intent.lower() in {"other", "general inquiry"}:
            return clean_message
        return f"{clean_intent}: {clean_message}"

    @staticmethod
    def _select_and_rank(chunks: List[ChunkResult], top_k: int) -> List[RecommendedKnowledgeItem]:
        """Deduplicates, sorts by relevance score descending, and re-ranks chunks."""
        seen_keys: set[Tuple[int, str]] = set()
        sorted_chunks = sorted(chunks, key=lambda c: c.relevance_score, reverse=True)
        selected: List[RecommendedKnowledgeItem] = []

        for chunk in sorted_chunks:
            text_clean = (chunk.text or "").strip()
            if not text_clean:
                continue
            dedup_key = (chunk.document_id, text_clean)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            selected.append(
                RecommendedKnowledgeItem(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    source=chunk.source_filename,
                    section=chunk.section,
                    page_number=chunk.page_number,
                    content=text_clean,
                    relevance_score=chunk.relevance_score,
                    rank=len(selected) + 1,
                )
            )
            if len(selected) >= top_k:
                break

        return selected

    async def recommend(
        self,
        rec_input: KnowledgeRecommendationInput,
        *,
        db: Optional[Session] = None,
        session_id: Optional[str] = None,
        message_id: Optional[int] = None,
    ) -> KnowledgeRecommendationOutput:
        """
        Retrieves grounded KB recommendations for a customer message and optional intent.
        Returns an explicit empty result (`retrieval_status="no_evidence"`) when no
        indexed chunks pass the relevance threshold.
        """
        started = time.perf_counter()
        retriever = self._resolve_retriever()
        query_used = self.build_retrieval_query(rec_input.customer_message, rec_input.intent)

        logger.info(
            "Running KnowledgeRecommendationAgent (intent=%s, top_k=%d, threshold=%.2f, message_id=%s)",
            rec_input.intent,
            rec_input.top_k,
            rec_input.score_threshold,
            message_id,
        )

        try:
            retrieval_response = retriever.retrieve(
                query=query_used,
                db=db,
                product_domain=rec_input.product_domain,
                top_k=rec_input.top_k,
                score_threshold=rec_input.score_threshold,
            )
            if not isinstance(retrieval_response, RetrievalResponse):
                raise RetrievalError("Retriever returned an invalid response object.")

            if not retrieval_response.has_relevant_evidence or not retrieval_response.results:
                output = KnowledgeRecommendationOutput(
                    query_used=query_used,
                    recommendations=[],
                    total_results=0,
                    retrieval_status="no_evidence",
                    message=retrieval_response.message or "No relevant evidence found in the knowledge base.",
                )
            else:
                ranked_items = self._select_and_rank(retrieval_response.results, rec_input.top_k)
                if not ranked_items:
                    output = KnowledgeRecommendationOutput(
                        query_used=query_used,
                        recommendations=[],
                        total_results=0,
                        retrieval_status="no_evidence",
                        message="Retrieved candidates contained no usable content.",
                    )
                else:
                    output = KnowledgeRecommendationOutput(
                        query_used=query_used,
                        recommendations=ranked_items,
                        total_results=len(ranked_items),
                        retrieval_status="success",
                        message=f"Selected {len(ranked_items)} grounded knowledge recommendation(s).",
                    )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            if db is not None:
                self._record_agent_run(
                    db=db,
                    session_id=session_id,
                    message_id=message_id,
                    status="failed",
                    latency_ms=latency_ms,
                    input_payload=rec_input.model_dump(),
                    error_message=str(exc),
                )
            raise

        latency_ms = int((time.perf_counter() - started) * 1000)
        if db is not None:
            if message_id is not None and output.recommendations:
                self.persist_recommendations(db=db, message_id=message_id, output=output)
            self._record_agent_run(
                db=db,
                session_id=session_id,
                message_id=message_id,
                status="success",
                latency_ms=latency_ms,
                input_payload=rec_input.model_dump(),
                output_payload=output.model_dump(),
            )

        return output

    @staticmethod
    def _resolve_db_chunk_id(db: Session, item: RecommendedKnowledgeItem) -> Optional[int]:
        """
        Resolves the relational `kb_chunk.id` for a retrieved item.
        Note: `KnowledgeRetriever` may return `chunk_index` when `chunk_id` is absent from
        Chroma metadata, so we also look up by `(document_id, embedding_ref / chunk_index)`.
        """
        by_embedding_ref = (
            db.query(KBChunk.id)
            .filter(
                KBChunk.document_id == item.document_id,
                KBChunk.embedding_ref == f"chunk_{item.document_id}_{item.chunk_id}",
            )
            .first()
        )
        if by_embedding_ref:
            return int(by_embedding_ref[0])

        by_pk = db.query(KBChunk.id).filter(KBChunk.id == item.chunk_id).first()
        if by_pk:
            return int(by_pk[0])

        return None

    @classmethod
    def persist_recommendations(
        cls,
        db: Session,
        message_id: int,
        output: KnowledgeRecommendationOutput,
        commit: bool = True,
    ) -> List[Recommendation]:
        """Persists ranked Recommendation rows linked to `message_id` and `kb_chunk.id`."""
        db.query(Recommendation).filter(Recommendation.message_id == message_id).delete()
        persisted: List[Recommendation] = []

        for item in output.recommendations:
            resolved_chunk_id = cls._resolve_db_chunk_id(db, item)
            if resolved_chunk_id is None:
                logger.warning(
                    "Skipping Recommendation persistence: could not resolve kb_chunk for doc_id=%d, chunk_ref=%d",
                    item.document_id,
                    item.chunk_id,
                )
                continue

            rec = Recommendation(
                message_id=message_id,
                chunk_id=resolved_chunk_id,
                relevance_score=item.relevance_score,
                rank=item.rank,
            )
            db.add(rec)
            persisted.append(rec)

        if commit:
            db.commit()
            for rec in persisted:
                db.refresh(rec)
        else:
            db.flush()
        return persisted

    @staticmethod
    def _record_agent_run(
        db: Session,
        session_id: Optional[str],
        message_id: Optional[int],
        status: str,
        latency_ms: int,
        input_payload: Optional[dict] = None,
        output_payload: Optional[dict] = None,
        error_message: Optional[str] = None,
    ) -> None:
        run = AgentRun(
            session_id=session_id,
            message_id=message_id,
            agent_name="knowledge_recommendation",
            status=status,
            attempts=1,
            latency_ms=latency_ms,
            input_json=json.dumps(input_payload) if input_payload is not None else None,
            output_json=json.dumps(output_payload) if output_payload is not None else None,
            error_message=error_message,
        )
        db.add(run)
        db.commit()
