import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import httpx
import groq
import pytest
from app.models.session import AgentRun, CoachingFeedback, CoachingTip, Message, Session as SessionModel
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.coaching import CoachingInput, CoachingOutput
from app.schemas.recommendation import KnowledgeRecommendationOutput, RecommendedKnowledgeItem
from app.services.agents.coaching import CoachingAgent
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.provider import LLMResponseError, LLMTimeoutError


def _make_mock_provider(payloads=None, side_effect=None):
    client = MagicMock()
    completions = MagicMock()
    if side_effect is not None:
        completions.create = AsyncMock(side_effect=side_effect)
    else:
        responses = [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=p if isinstance(p, str) else json.dumps(p))
                    )
                ],
                model="openai/gpt-oss-120b",
                usage=SimpleNamespace(prompt_tokens=40, completion_tokens=30, total_tokens=70),
            )
            for p in payloads
        ]
        completions.create = AsyncMock(side_effect=responses)
    client.chat = SimpleNamespace(completions=completions)
    return GroqProvider(client=client), completions.create


def _sample_analysis() -> IntentSentimentOutput:
    return IntentSentimentOutput(
        intent="Refund request",
        sentiment="Negative",
        emotional_state="Frustrated",
        frustration_level=7.0,
        satisfaction_trend="Declining",
        confidence=0.95,
    )


def _sample_knowledge_success() -> KnowledgeRecommendationOutput:
    return KnowledgeRecommendationOutput(
        query_used="Refund request: Where is my refund?",
        recommendations=[
            RecommendedKnowledgeItem(
                chunk_id=1,
                document_id=1,
                source="refund_policy.pdf",
                section="Refund Timelines",
                page_number=2,
                content="Approved refunds appear on your bank statement within 5-7 business days.",
                relevance_score=0.91,
                rank=1,
            )
        ],
        total_results=1,
        retrieval_status="success",
        message="Selected 1 grounded knowledge recommendation.",
    )


def _sample_knowledge_empty() -> KnowledgeRecommendationOutput:
    return KnowledgeRecommendationOutput(
        query_used="Unknown policy question",
        recommendations=[],
        total_results=0,
        retrieval_status="no_evidence",
        message="No relevant evidence found in the knowledge base.",
    )


@pytest.mark.asyncio
async def test_coaching_valid_structured_response_and_kb_grounding():
    payload = {
        "suggested_reply": "I'm sorry for the wait. Approved refunds appear on your bank statement within 5-7 business days—may I check your order number?",
        "alternative_replies": ["Let me look up your order number to verify the 5-7 business day refund status."],
        "empathy_score": 9.0,
        "clarity_score": 9.2,
        "tone_score": 8.9,
        "accuracy_score": 9.5,
        "ownership_score": 8.8,
        "coaching_feedback": "Strong empathy combined with exact 5-7 business day refund timeline from refund_policy.pdf.",
        "coaching_tips": [
            {"category": "empathy", "tip_text": "Acknowledge frustration before asking for the order ID."},
            {"category": "accuracy", "tip_text": "Quote the exact 5-7 business day timeline."},
        ],
        "insufficient_knowledge": False,
        "knowledge_gap_note": None,
    }
    provider, mock_create = _make_mock_provider([payload])
    agent = CoachingAgent(llm_provider=provider)

    result = await agent.generate_coaching(
        CoachingInput(
            customer_message="Where is my refund? It's taking forever.",
            product_context="ShopNest",
            intent_sentiment=_sample_analysis(),
            knowledge_recommendations=_sample_knowledge_success(),
        )
    )

    assert isinstance(result, CoachingOutput)
    assert "5-7 business days" in result.suggested_reply
    assert result.empathy_score == 9.0
    assert result.accuracy_score == 9.5
    assert result.ownership_score == 8.8
    assert len(result.coaching_tips) == 2
    assert result.insufficient_knowledge is False

    user_prompt = mock_create.call_args.kwargs["messages"][1]["content"]
    assert "refund_policy.pdf" in user_prompt
    assert "5-7 business days" in user_prompt


@pytest.mark.asyncio
async def test_coaching_insufficient_evidence_handling():
    # Even if LLM sets insufficient_knowledge=False, agent must enforce True when RAG has no_evidence
    payload = {
        "suggested_reply": "I understand your question. Let me verify this with our specialist team and follow up shortly.",
        "alternative_replies": [],
        "empathy_score": 8.0,
        "clarity_score": 8.5,
        "tone_score": 8.5,
        "accuracy_score": 8.0,
        "ownership_score": 8.0,
        "coaching_feedback": "Safe response without inventing unsupported policy details.",
        "coaching_tips": [{"category": "knowledge_gap", "tip_text": "Avoid guessing policy terms."}],
        "insufficient_knowledge": False,
        "knowledge_gap_note": None,
    }
    provider, mock_create = _make_mock_provider([payload])
    agent = CoachingAgent(llm_provider=provider)

    result = await agent.generate_coaching(
        CoachingInput(
            customer_message="Do you cover cosmic ray damage on Mars?",
            intent_sentiment=_sample_analysis(),
            knowledge_recommendations=_sample_knowledge_empty(),
        )
    )

    assert result.insufficient_knowledge is True
    assert result.knowledge_gap_note is not None
    user_prompt = mock_create.call_args.kwargs["messages"][1]["content"]
    assert "NO RELEVANT KNOWLEDGE BASE EVIDENCE RETRIEVED" in user_prompt


@pytest.mark.asyncio
async def test_coaching_invalid_llm_output_raises_error():
    invalid_payloads = [
        "{not valid json",
        {"suggested_reply": "Hi", "empathy_score": 15.0},  # out-of-range & missing fields
    ]
    provider, mock_create = _make_mock_provider(invalid_payloads)
    agent = CoachingAgent(llm_provider=provider)

    with pytest.raises(LLMResponseError):
        await agent.generate_coaching(
            CoachingInput(
                customer_message="Where is my refund?",
                intent_sentiment=_sample_analysis(),
                knowledge_recommendations=_sample_knowledge_success(),
            )
        )
    assert mock_create.await_count == 2


@pytest.mark.asyncio
async def test_coaching_provider_failure_records_failed_agent_run(db_session):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    provider, _ = _make_mock_provider(side_effect=groq.APITimeoutError(request=req))
    agent = CoachingAgent(llm_provider=provider)

    sess = SessionModel(id="sess-coach-fail", mode="manual", product_context="ShopNest", scenario="Refund")
    db_session.add(sess)
    db_session.flush()
    msg = Message(session_id=sess.id, sender="customer", text="Refund status?", turn_number=1)
    db_session.add(msg)
    db_session.commit()

    with pytest.raises(LLMTimeoutError):
        await agent.generate_coaching(
            CoachingInput(
                customer_message=msg.text,
                intent_sentiment=_sample_analysis(),
                knowledge_recommendations=_sample_knowledge_success(),
            ),
            db=db_session,
            session_id=sess.id,
            message_id=msg.id,
        )

    run = db_session.query(AgentRun).filter(
        AgentRun.message_id == msg.id,
        AgentRun.agent_name == "coaching_suggestion",
    ).first()
    assert run is not None
    assert run.status == "failed"


@pytest.mark.asyncio
async def test_coaching_persistence_feedback_tips_and_agent_run(db_session):
    payload = {
        "suggested_reply": "I apologize for the delay and have checked your refund timeline (5-7 business days).",
        "alternative_replies": [],
        "empathy_score": 8.7,
        "clarity_score": 9.1,
        "tone_score": 9.0,
        "accuracy_score": 9.4,
        "ownership_score": 8.9,
        "coaching_feedback": "Clear, empathetic, and grounded in policy.",
        "coaching_tips": [
            {"category": "empathy", "tip_text": "Validate wait time."},
            {"category": "clarity", "tip_text": "State 5-7 business days clearly."},
        ],
        "insufficient_knowledge": False,
        "knowledge_gap_note": None,
    }
    provider, _ = _make_mock_provider([payload])
    agent = CoachingAgent(llm_provider=provider)

    sess = SessionModel(id="sess-coach-ok", mode="manual", product_context="ShopNest", scenario="Refund")
    db_session.add(sess)
    db_session.flush()
    msg = Message(session_id=sess.id, sender="customer", text="Where is my refund?", turn_number=1)
    db_session.add(msg)
    db_session.commit()

    output = await agent.generate_coaching(
        CoachingInput(
            customer_message=msg.text,
            intent_sentiment=_sample_analysis(),
            knowledge_recommendations=_sample_knowledge_success(),
        ),
        db=db_session,
        session_id=sess.id,
        message_id=msg.id,
    )

    assert output.tone_score == 9.0
    fb = db_session.query(CoachingFeedback).filter(CoachingFeedback.message_id == msg.id).first()
    assert fb is not None
    assert fb.tone_score == 9.0
    assert fb.clarity_score == 9.1
    tips = db_session.query(CoachingTip).filter(CoachingTip.feedback_id == fb.id).order_by(CoachingTip.position).all()
    assert len(tips) == 2
    assert tips[0].category == "empathy"
    assert tips[1].position == 2

    run = db_session.query(AgentRun).filter(
        AgentRun.message_id == msg.id,
        AgentRun.agent_name == "coaching_suggestion",
    ).first()
    assert run is not None
    assert run.status == "success"
