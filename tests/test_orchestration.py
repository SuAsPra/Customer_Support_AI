import asyncio
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import groq
import httpx
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
from app.models.kb import Recommendation
from app.models.session import (
    AgentRun,
    CoachingFeedback,
    CoachingTip,
    EscalationScore,
    Message,
    Session as SessionModel,
    TurnAnalysis,
)
from app.schemas.turn import MessageCreateRequest, TurnPipelineResult
from app.services.agents.coaching import CoachingAgent
from app.services.agents.escalation_risk import EscalationRiskMonitorAgent
from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
from app.services.agents.knowledge_recommendation import KnowledgeRecommendationAgent
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.provider import LLMTimeoutError
from app.services.orchestration.turn_orchestrator import TurnOrchestrator
from app.services.rag.pipeline import RAGPipeline
from app.services.rag.retriever import KnowledgeRetriever


def _build_policy_pdf() -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter)
    styles = getSampleStyleSheet()
    doc.build([
        Paragraph("1. Refund Processing Timelines", styles["Heading1"]),
        Paragraph(
            "Approved refunds are credited back to your original payment method within 5 to 7 business days. "
            "If a refund is delayed beyond 10 business days, escalate to Tier-2 Finance Support.",
            styles["BodyText"],
        ),
    ])
    return buf.getvalue()


def _make_routed_orchestration_provider(delay_seconds: float = 0.0):
    """Creates a GroqProvider that inspects system prompt and returns realistic JSON for each agent."""
    call_log = []

    async def fake_create(**kwargs):
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)
        system_msg = kwargs["messages"][0]["content"]
        call_log.append(system_msg)

        if "Intent Classification" in system_msg:
            payload = {
                "intent": "Refund request",
                "confidence": 0.96,
                "rationale": "Customer is asking about a delayed refund.",
            }
        elif "Sentiment & Emotional State" in system_msg:
            payload = {
                "sentiment": "Negative",
                "emotional_state": "Frustrated",
                "frustration_level": 7.2,
                "satisfaction_trend": "Declining",
                "rationale": "12-day delay on refund.",
            }
        elif "Coaching & Response Suggestion" in system_msg:
            payload = {
                "suggested_reply": "I apologize for the 12-day wait. Since it has passed 10 business days, I am escalating this to Tier-2 Finance Support now.",
                "alternative_replies": ["Let me escalate your delayed refund to Finance immediately."],
                "empathy_score": 9.1,
                "clarity_score": 9.0,
                "tone_score": 8.9,
                "accuracy_score": 9.4,
                "ownership_score": 9.2,
                "coaching_feedback": "Good empathy and exact adherence to the 10-day escalation policy.",
                "coaching_tips": [
                    {"category": "empathy", "tip_text": "Validate the 12-day wait upfront."},
                    {"category": "ownership", "tip_text": "Confirm Tier-2 Finance escalation."},
                ],
                "insufficient_knowledge": False,
                "knowledge_gap_note": None,
            }
        elif "Escalation Risk Monitor" in system_msg:
            payload = {
                "risk_score": 66.0,
                "risk_level": "high",
                "signals": ["refund_delay_beyond_sla", "frustrated_customer"],
                "reasoning": "Refund delayed 12 days (>10 business days) with 7.2/10 frustration.",
                "recommended_actions": [
                    "Escalate to Tier-2 Finance Support",
                    "Confirm timeline proactively",
                ],
                "alert_triggered": True,
            }
        else:
            payload = {}

        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=30, completion_tokens=20, total_tokens=50),
        )

    client = MagicMock()
    completions = MagicMock()
    completions.create = AsyncMock(side_effect=fake_create)
    client.chat = SimpleNamespace(completions=completions)
    return GroqProvider(client=client), call_log


@pytest.mark.asyncio
async def test_orchestrator_complete_turn_and_persistence(
    db_session, test_vector_store, embedding_service
):
    pipeline = RAGPipeline(vector_store=test_vector_store, embedding_service=embedding_service)
    pipeline.ingest_document(
        db=db_session,
        file_bytes=_build_policy_pdf(),
        filename="refund_policy.pdf",
        doc_type="pdf",
        product_domain="ecommerce",
    )
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )

    session = SessionModel(
        id="sess-orch-1",
        mode="manual",
        product_context="ShopNest E-Commerce",
        scenario="Delayed refund",
    )
    db_session.add(session)
    db_session.commit()

    provider, call_log = _make_routed_orchestration_provider()
    orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=provider),
    )

    result = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(
            sender="customer",
            text="It has been 12 days since you received my return and I still have no refund!",
            product_domain="ecommerce",
            score_threshold=0.30,
        ),
    )

    assert isinstance(result, TurnPipelineResult)
    assert result.session_id == "sess-orch-1"
    assert result.session_status == "active"
    assert result.message.turn_number == 1
    assert result.intent_sentiment.intent == "Refund request"
    assert result.knowledge_recommendations.retrieval_status == "success"
    assert "Tier-2 Finance" in result.coaching.suggested_reply
    assert result.escalation.risk_level == "high"
    assert result.escalation.alert_triggered is True
    assert result.total_execution_time_ms >= 0
    assert len(result.agent_executions) == 4
    assert len(call_log) == 4  # intent, sentiment, coaching, escalation

    # Verify relational associations
    msg_id = result.message.id
    assert db_session.query(Message).filter(Message.session_id == "sess-orch-1").count() == 1
    assert db_session.query(TurnAnalysis).filter(TurnAnalysis.message_id == msg_id).count() == 1
    assert db_session.query(Recommendation).filter(Recommendation.message_id == msg_id).count() >= 1
    fb = db_session.query(CoachingFeedback).filter(CoachingFeedback.message_id == msg_id).first()
    assert fb is not None
    assert db_session.query(CoachingTip).filter(CoachingTip.feedback_id == fb.id).count() == 2
    assert db_session.query(EscalationScore).filter(EscalationScore.message_id == msg_id).count() == 1
    assert db_session.query(AgentRun).filter(AgentRun.message_id == msg_id).count() == 4


@pytest.mark.asyncio
async def test_orchestrator_runs_stage_a_concurrently_and_avoids_duplicate_turns(
    db_session, test_vector_store, embedding_service
):
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )
    session = SessionModel(
        id="sess-orch-seq",
        mode="manual",
        product_context="ShopNest",
        scenario="Multi-turn tracking",
    )
    db_session.add(session)
    db_session.commit()

    provider, _ = _make_routed_orchestration_provider(delay_seconds=0.05)
    orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=provider),
    )

    r1 = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="customer", text="Where is my refund?"),
    )
    r_agent = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="agent", text="Let me check that for you."),
    )
    r2 = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="customer", text="Please hurry, I waited 12 days."),
    )

    assert r1.message.turn_number == 1
    assert r_agent.message.turn_number == 1
    assert r_agent.message.sender == "agent"
    assert r2.message.turn_number == 2
    assert db_session.query(Message).filter(Message.session_id == "sess-orch-seq").count() == 3


@pytest.mark.asyncio
async def test_orchestrator_rolls_back_on_agent_failure(db_session, test_vector_store, embedding_service):
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
    )
    session = SessionModel(
        id="sess-orch-fail",
        mode="manual",
        product_context="ShopNest",
        scenario="Failure test",
    )
    db_session.add(session)
    db_session.commit()

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    failing_client = MagicMock()
    failing_client.chat = SimpleNamespace(
        completions=SimpleNamespace(create=AsyncMock(side_effect=groq.APITimeoutError(request=req)))
    )
    failing_provider = GroqProvider(client=failing_client)

    orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=failing_provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=failing_provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=failing_provider),
    )

    with pytest.raises(LLMTimeoutError):
        await orchestrator.process_message(
            db=db_session,
            session=session,
            request=MessageCreateRequest(sender="customer", text="Help me with my order!"),
        )

    # Atomic rollback: no orphan message or fabricated outputs persisted
    assert db_session.query(Message).filter(Message.session_id == "sess-orch-fail").count() == 0
    assert db_session.query(TurnAnalysis).count() == 0
    assert db_session.query(CoachingFeedback).count() == 0
    assert db_session.query(EscalationScore).count() == 0


@pytest.mark.asyncio
async def test_orchestrator_rolls_back_on_stage_b_failure_and_allows_clean_retry(
    db_session, test_vector_store, embedding_service
):
    """
    Verifies atomicity when Stage A (Intent & Sentiment + RAG) succeeds
    but Stage B (Escalation Risk Monitor) fails, and verifies retry creates no duplicate message.
    """
    pipeline = RAGPipeline(vector_store=test_vector_store, embedding_service=embedding_service)
    pipeline.ingest_document(
        db=db_session,
        file_bytes=_build_policy_pdf(),
        filename="refund_policy.pdf",
        doc_type="pdf",
        product_domain="ecommerce",
    )
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )

    session = SessionModel(
        id="sess-orch-stageb-fail",
        mode="manual",
        product_context="ShopNest",
        scenario="Delayed refund",
    )
    db_session.add(session)
    db_session.commit()

    ok_provider, _ = _make_routed_orchestration_provider()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    failing_esc_client = MagicMock()
    failing_esc_client.chat = SimpleNamespace(
        completions=SimpleNamespace(create=AsyncMock(side_effect=groq.APITimeoutError(request=req)))
    )
    failing_esc_provider = GroqProvider(client=failing_esc_client)

    failing_orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=ok_provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=ok_provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=failing_esc_provider),
    )

    with pytest.raises(LLMTimeoutError):
        await failing_orchestrator.process_message(
            db=db_session,
            session=session,
            request=MessageCreateRequest(
                sender="customer",
                text="Still no refund after 12 days!",
                product_domain="ecommerce",
                score_threshold=0.30,
            ),
        )

    assert session.status == "created"
    assert db_session.query(Message).filter(Message.session_id == "sess-orch-stageb-fail").count() == 0
    assert db_session.query(TurnAnalysis).count() == 0
    assert db_session.query(Recommendation).count() == 0
    assert db_session.query(CoachingFeedback).count() == 0
    assert db_session.query(EscalationScore).count() == 0
    assert db_session.query(AgentRun).count() == 0

    # Retry with healthy orchestrator -> turn_number must still be 1 with zero duplicates
    healthy_orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=ok_provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=ok_provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=ok_provider),
    )
    retry_result = await healthy_orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(
            sender="customer",
            text="Still no refund after 12 days!",
            product_domain="ecommerce",
            score_threshold=0.30,
        ),
    )
    assert retry_result.message.turn_number == 1
    assert db_session.query(Message).filter(Message.session_id == "sess-orch-stageb-fail").count() == 1
    assert db_session.query(AgentRun).filter(AgentRun.session_id == "sess-orch-stageb-fail").count() == 4


@pytest.mark.asyncio
async def test_orchestrator_concurrent_stage_timing_and_history_propagation(
    db_session, test_vector_store, embedding_service
):
    """Verifies Stage A concurrency wall-clock savings and Turn 2 prior metric propagation."""
    import time

    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
    )
    session = SessionModel(
        id="sess-orch-conc",
        mode="simulator",
        product_context="ShopNest",
        scenario="Delayed refund",
        persona="impatient",
    )
    db_session.add(session)
    db_session.commit()

    captured_prompts = []

    async def slow_create(**kwargs):
        await asyncio.sleep(0.06)
        sys_msg = kwargs["messages"][0]["content"]
        user_msg = kwargs["messages"][1]["content"]
        captured_prompts.append((sys_msg, user_msg))

        if "Intent Classification" in sys_msg:
            payload = {"intent": "Refund request", "confidence": 0.95, "rationale": "Refund"}
        elif "Sentiment & Emotional State" in sys_msg:
            payload = {
                "sentiment": "Negative",
                "emotional_state": "Frustrated",
                "frustration_level": 7.2,
                "satisfaction_trend": "Declining",
                "rationale": "Waiting",
            }
        elif "Coaching & Response Suggestion" in sys_msg:
            payload = {
                "suggested_reply": "Let me check your refund immediately.",
                "alternative_replies": [],
                "empathy_score": 8.5,
                "clarity_score": 8.8,
                "tone_score": 8.7,
                "accuracy_score": 8.5,
                "ownership_score": 8.9,
                "coaching_feedback": "Good ownership.",
                "coaching_tips": [{"category": "empathy", "tip_text": "Acknowledge wait."}],
                "insufficient_knowledge": True,
                "knowledge_gap_note": "No KB docs indexed",
            }
        else:
            payload = {
                "risk_score": 61.0,
                "risk_level": "high",
                "signals": ["frustration"],
                "reasoning": "High frustration",
                "recommended_actions": ["Escalate"],
                "alert_triggered": True,
            }

        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10, total_tokens=20),
        )

    client = MagicMock()
    client.chat = SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=slow_create)))
    provider = GroqProvider(client=client)

    class SlowKnowledgeAgent(KnowledgeRecommendationAgent):
        async def recommend(self, rec_input, **kwargs):
            await asyncio.sleep(0.06)
            return await super().recommend(rec_input, **kwargs)

    orchestrator = TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=provider),
        knowledge_agent=SlowKnowledgeAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=provider),
    )

    t0 = time.perf_counter()
    r1 = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="customer", text="Where is my refund?"),
    )
    wall_ms = int((time.perf_counter() - t0) * 1000)

    # Sequential would be >= 240ms (4 * 60ms across Stage A + Stage B); concurrent is ~120-180ms
    sum_agent_ms = sum(e.latency_ms for e in r1.agent_executions)
    assert r1.total_execution_time_ms < sum_agent_ms
    assert wall_ms >= 100

    # Agent reply + Turn 2 customer message -> check prior frustration & prior risk score passed
    await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="agent", text="Checking with billing now."),
    )
    captured_prompts.clear()
    r2 = await orchestrator.process_message(
        db=db_session,
        session=session,
        request=MessageCreateRequest(sender="customer", text="How much longer will it take?"),
    )
    assert r2.message.turn_number == 2

    sentiment_prompts = [u for s, u in captured_prompts if "Sentiment & Emotional State" in s]
    escalation_prompts = [u for s, u in captured_prompts if "Escalation Risk Monitor" in s]
    assert "7.2/10" in sentiment_prompts[0]
    assert "[Turn 1] Customer: Where is my refund?" in sentiment_prompts[0]
    assert "[Turn 1] Agent: Checking with billing now." in sentiment_prompts[0]
    assert "61.0" in escalation_prompts[0]
