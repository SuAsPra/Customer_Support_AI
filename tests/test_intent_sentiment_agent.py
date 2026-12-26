import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import pytest
from pydantic import ValidationError
from app.models.session import AgentRun, Message, Session as SessionModel, TurnAnalysis
from app.schemas.analysis import IntentSentimentInput, IntentSentimentOutput
from app.schemas.simulator import ConversationTurn
from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.provider import LLMResponseError


def _make_routed_provider(intent_payload, sentiment_payload):
    """
    Creates a GroqProvider backed by a mocked AsyncGroq client that routes responses
    based on whether the system prompt is for Intent Classification or Sentiment Analysis.
    """
    captured_calls = []

    async def fake_create(**kwargs):
        captured_calls.append(kwargs)
        system_msg = kwargs["messages"][0]["content"]
        if "Intent Classification" in system_msg:
            payload = intent_payload.pop(0) if isinstance(intent_payload, list) else intent_payload
        else:
            payload = sentiment_payload.pop(0) if isinstance(sentiment_payload, list) else sentiment_payload

        content = payload if isinstance(payload, str) else json.dumps(payload)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15, total_tokens=35),
        )

    client = MagicMock()
    completions = MagicMock()
    completions.create = AsyncMock(side_effect=fake_create)
    client.chat = SimpleNamespace(completions=completions)
    return GroqProvider(client=client), captured_calls


@pytest.mark.asyncio
async def test_intent_classification_and_negative_frustrated_customer():
    provider, _ = _make_routed_provider(
        intent_payload={"intent": "Delivery issue", "confidence": 0.94, "rationale": "Package missing"},
        sentiment_payload={
            "sentiment": "Negative",
            "emotional_state": "Frustrated",
            "frustration_level": 7.5,
            "satisfaction_trend": "Declining",
            "rationale": "Customer annoyed about missing shipment",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    result = await agent.analyze_turn(
        IntentSentimentInput(
            customer_message="Tracking says delivered, but my package is nowhere on my porch!",
            product_context="ShopNest Order Delivery",
        )
    )

    assert isinstance(result, IntentSentimentOutput)
    assert result.intent == "Delivery issue"
    assert result.sentiment == "Negative"
    assert result.emotional_state == "Frustrated"
    assert result.frustration_level == 7.5
    assert result.satisfaction_trend == "Declining"
    assert result.confidence == 0.94


@pytest.mark.asyncio
async def test_positive_sentiment_and_high_satisfaction():
    provider, _ = _make_routed_provider(
        intent_payload={"intent": "Refund request", "confidence": 0.91, "rationale": "Confirming refund"},
        sentiment_payload={
            "sentiment": "Positive",
            "emotional_state": "Satisfied",
            "frustration_level": 0.5,
            "satisfaction_trend": "Improving",
            "rationale": "Customer expresses gratitude",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    result = await agent.analyze_turn(
        IntentSentimentInput(
            customer_message="Thank you so much! Seeing the refund confirmation really helps.",
            previous_frustration_level=7.0,
        )
    )

    assert result.intent == "Refund request"
    assert result.sentiment == "Positive"
    assert result.emotional_state == "Satisfied"
    assert result.frustration_level == 0.5
    assert result.satisfaction_trend == "Improving"


@pytest.mark.asyncio
async def test_high_frustration_score_angry_customer():
    provider, _ = _make_routed_provider(
        intent_payload={"intent": "Payment issue", "confidence": 0.98, "rationale": "Double charge"},
        sentiment_payload={
            "sentiment": "Negative",
            "emotional_state": "Angry",
            "frustration_level": 9.4,
            "satisfaction_trend": "Declining",
            "rationale": "Demanding immediate reversal and supervisor",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    result = await agent.analyze_turn(
        IntentSentimentInput(
            customer_message="I was charged $199 twice! Fix this immediately or transfer me to a supervisor!",
        )
    )

    assert result.intent == "Payment issue"
    assert result.emotional_state == "Angry"
    assert result.frustration_level == 9.4
    assert result.sentiment == "Negative"


@pytest.mark.asyncio
async def test_conversation_history_and_previous_frustration_passed_to_prompts():
    provider, captured_calls = _make_routed_provider(
        intent_payload={"intent": "Product issue", "confidence": 0.9, "rationale": "Reset failed"},
        sentiment_payload={
            "sentiment": "Negative",
            "emotional_state": "Confused",
            "frustration_level": 5.5,
            "satisfaction_trend": "Stable",
            "rationale": "Still unsure after troubleshooting step",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    history = [
        ConversationTurn(sender="customer", text="My headphones won't pair.", turn_number=1),
        ConversationTurn(sender="agent", text="Hold Power and Volume Down for 10 seconds.", turn_number=1),
    ]

    result = await agent.analyze_turn(
        IntentSentimentInput(
            customer_message="I held the buttons, what color should the light flash?",
            conversation_history=history,
            product_context="ApexGear Headphones",
            previous_frustration_level=5.0,
        )
    )

    assert result.emotional_state == "Confused"
    assert len(captured_calls) == 2
    for call in captured_calls:
        user_prompt = call["messages"][1]["content"]
        assert "[Turn 1] Customer: My headphones won't pair." in user_prompt
        assert "[Turn 1] Agent: Hold Power and Volume Down for 10 seconds." in user_prompt
    sentiment_calls = [c for c in captured_calls if "Sentiment" in c["messages"][0]["content"]]
    assert "5.0/10" in sentiment_calls[0]["messages"][1]["content"]


@pytest.mark.asyncio
async def test_invalid_json_raises_llm_response_error():
    provider, _ = _make_routed_provider(
        intent_payload=["{invalid json", "still not json"],
        sentiment_payload=[
            {
                "sentiment": "Neutral",
                "emotional_state": "Calm",
                "frustration_level": 1.0,
                "satisfaction_trend": "Stable",
            },
            {
                "sentiment": "Neutral",
                "emotional_state": "Calm",
                "frustration_level": 1.0,
                "satisfaction_trend": "Stable",
            },
        ],
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    with pytest.raises(LLMResponseError):
        await agent.analyze_turn(IntentSentimentInput(customer_message="Where is my order?"))


@pytest.mark.asyncio
async def test_missing_fields_raises_llm_response_error():
    provider, _ = _make_routed_provider(
        intent_payload=[{"confidence": 0.8}, {"confidence": 0.8}],  # missing 'intent'
        sentiment_payload={
            "sentiment": "Neutral",
            "emotional_state": "Calm",
            "frustration_level": 2.0,
            "satisfaction_trend": "Stable",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    with pytest.raises(LLMResponseError):
        await agent.analyze_turn(IntentSentimentInput(customer_message="Where is my order?"))


def test_pydantic_validation_failures():
    with pytest.raises(ValidationError):
        IntentSentimentOutput(
            intent="Unknown Intent",
            sentiment="Negative",
            emotional_state="Frustrated",
            frustration_level=5.0,
            satisfaction_trend="Declining",
        )

    with pytest.raises(ValidationError):
        IntentSentimentOutput(
            intent="Order status",
            sentiment="Negative",
            emotional_state="Frustrated",
            frustration_level=12.5,  # > 10.0 invalid
            satisfaction_trend="Declining",
        )

    with pytest.raises(ValidationError):
        IntentSentimentOutput(
            intent="Order status",
            sentiment="Neutral",
            emotional_state="Calm",
            frustration_level=2.0,
            satisfaction_trend="Worsening",  # invalid enum
        )


@pytest.mark.asyncio
async def test_intent_sentiment_persists_turn_analysis_and_agent_run(db_session):
    sess = SessionModel(
        id="sess-test-analysis",
        mode="manual",
        product_context="ShopNest",
        scenario="Delayed order",
    )
    db_session.add(sess)
    db_session.flush()

    msg = Message(
        session_id=sess.id,
        sender="customer",
        text="Where is my package? It's 4 days late.",
        turn_number=1,
    )
    db_session.add(msg)
    db_session.commit()
    db_session.refresh(msg)

    provider, _ = _make_routed_provider(
        intent_payload={"intent": "Order status", "confidence": 0.92, "rationale": "Asking tracking"},
        sentiment_payload={
            "sentiment": "Negative",
            "emotional_state": "Frustrated",
            "frustration_level": 6.0,
            "satisfaction_trend": "Declining",
            "rationale": "4 days late",
        },
    )
    agent = IntentSentimentAnalysisAgent(llm_provider=provider)

    output = await agent.analyze_turn(
        IntentSentimentInput(customer_message=msg.text),
        db=db_session,
        session_id=sess.id,
        message_id=msg.id,
    )

    assert output.intent == "Order status"
    stored = db_session.query(TurnAnalysis).filter(TurnAnalysis.message_id == msg.id).first()
    assert stored is not None
    assert stored.intent == "Order status"
    assert stored.emotion == "Frustrated"
    assert stored.frustration_level == 6.0
    assert stored.satisfaction_trend == "declining"
    assert stored.confidence == 0.92

    run = db_session.query(AgentRun).filter(AgentRun.message_id == msg.id).first()
    assert run is not None
    assert run.agent_name == "intent_sentiment_analysis"
    assert run.status == "success"
