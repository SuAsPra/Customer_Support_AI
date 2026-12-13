from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session as DBSession

from app.schemas.agents import SearchQueryRewrite
from app.schemas.kb import RetrievalResponse
from app.services.agents.knowledge import KnowledgeRecommendationAgent
from app.services.agents.llm import LLMClient


class FakeRetriever:
    default_top_k = 3
    default_threshold = 0.4

    def __init__(self):
        self.query = ""
        self.db = None
        self.settings = {}

    def retrieve(
        self,
        query: str,
        db: DBSession | None = None,
        product_domain: str | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> RetrievalResponse:
        self.query = query
        self.db = db
        self.settings = {
            "product_domain": product_domain,
            "top_k": top_k,
            "score_threshold": score_threshold,
        }
        return RetrievalResponse(
            query=query,
            total_results=0,
            has_relevant_evidence=False,
            results=[],
            message="No relevant evidence found.",
        )


@pytest.mark.asyncio
async def test_context_query_rewrite_is_configurable(monkeypatch, db_session):
    retriever = FakeRetriever()
    llm_client = LLMClient()
    calls = []

    async def fake_complete_json(**kwargs):
        calls.append(kwargs)
        return SearchQueryRewrite(query="refund delayed after return received")

    monkeypatch.setattr(
        "app.services.agents.knowledge.get_settings",
        lambda: SimpleNamespace(KNOWLEDGE_QUERY_REWRITE=True),
    )
    monkeypatch.setattr(llm_client, "complete_json", fake_complete_json)
    agent = KnowledgeRecommendationAgent(retriever=retriever, llm_client=llm_client)

    result = await agent.recommend(
        db=db_session,
        current_message="It still has not arrived.",
        history=[
            {"sender": "customer", "text": "I returned my earbuds two weeks ago."},
            {"sender": "agent", "text": "The return was received 10 days ago."},
        ],
        product_context="ShopNest ecommerce",
        scenario="Refund is delayed after a return.",
    )

    assert len(calls) == 1
    assert result.query_used == "refund delayed after return received"
    assert retriever.query == result.query_used
    assert retriever.db is db_session
    assert retriever.settings["top_k"] == 3
    assert retriever.settings["score_threshold"] == 0.4
    assert result.no_relevant_result is True
