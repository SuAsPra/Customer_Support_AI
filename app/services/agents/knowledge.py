from typing import List, Optional, Protocol

from sqlalchemy.orm import Session as DBSession

from app.schemas.agents import (
    KnowledgeRecommendation,
    KnowledgeRecommendationOutput,
    RecommendationReasons,
    SearchQueryRewrite,
)
from app.schemas.kb import RetrievalResponse
from app.core.config import get_settings
from app.services.agents.llm import LLMClient, load_prompt
from app.services.rag.retriever import KnowledgeRetriever


class KnowledgeRecommendationError(RuntimeError):
    """Raised when recommendation explanations do not match retrieved evidence."""


class RetrieverPort(Protocol):
    default_top_k: int
    default_threshold: float

    def retrieve(
        self,
        query: str,
        db: Optional[DBSession] = None,
        product_domain: Optional[str] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ) -> RetrievalResponse: ...


class KnowledgeRecommendationAgent:
    def __init__(
        self,
        retriever: Optional[RetrieverPort] = None,
        llm_client: Optional[LLMClient] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ):
        self.retriever = retriever or KnowledgeRetriever()
        self.llm_client = llm_client or LLMClient()
        self.top_k = top_k if top_k is not None else self.retriever.default_top_k
        self.score_threshold = (
            score_threshold if score_threshold is not None else self.retriever.default_threshold
        )

    async def recommend(
        self,
        *,
        db: Optional[DBSession] = None,
        current_message: str,
        history: List[dict],
        product_context: str,
        scenario: str,
    ) -> KnowledgeRecommendationOutput:
        relevant_history = history[-5:]
        query_parts = [product_context, scenario]
        query_parts.extend(
            f"{item['sender']}: {item['text']}" for item in relevant_history
        )
        query_parts.append("customer: " + current_message)
        query = " ".join(query_parts)[-2000:]
        settings = get_settings()
        if settings.KNOWLEDGE_QUERY_REWRITE:
            rewritten_query = await self.llm_client.complete_json(
                agent_name="knowledge_query_rewrite",
                system_prompt=load_prompt("knowledge_recommendation.md"),
                user_payload={"task": "rewrite_query", "conversation_context": query},
                response_model=SearchQueryRewrite,
                temperature=0.1,
            )
            query = rewritten_query.query.strip()
            if not query:
                raise KnowledgeRecommendationError(
                    "Knowledge query rewriting returned an empty search query."
                )
        retrieved = self.retriever.retrieve(
            query=query,
            db=db,
            product_domain=None,
            top_k=self.top_k,
            score_threshold=self.score_threshold,
        )

        if not retrieved.results:
            return KnowledgeRecommendationOutput(
                query_used=query,
                recommendations=[],
                no_relevant_result=True,
            )

        candidates = [
            {
                "rank": item.rank,
                "title": item.section or item.source_filename,
                "source": item.source_filename,
                "section": item.section,
                "snippet": item.text,
            }
            for item in retrieved.results
        ]
        explanations = await self.llm_client.complete_json(
            agent_name="knowledge_recommendation",
            system_prompt=load_prompt("knowledge_recommendation.md"),
            user_payload={
                "task": "explain_recommendations",
                "query": query,
                "retrieved_chunks": candidates,
            },
            response_model=RecommendationReasons,
            temperature=0.1,
        )
        reason_by_rank = {item.rank: item.reason for item in explanations.recommendations}
        expected_ranks = {item.rank for item in retrieved.results}
        if set(reason_by_rank) != expected_ranks:
            raise KnowledgeRecommendationError(
                "Recommendation explanations must map exactly to the retrieved chunk ranks."
            )

        recommendations = [
            KnowledgeRecommendation(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                title=item.section or item.source_filename,
                source=item.source_filename,
                section=item.section,
                snippet=item.text,
                relevance_score=item.relevance_score,
                reason=reason_by_rank[item.rank],
            )
            for item in retrieved.results
        ]
        return KnowledgeRecommendationOutput(
            query_used=query,
            recommendations=recommendations,
            no_relevant_result=False,
        )
