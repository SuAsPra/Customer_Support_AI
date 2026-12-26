import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import groq
import httpx
import pytest
from pydantic import ValidationError
from app.models.session import AgentRun, EscalationScore, Message, Session as SessionModel
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.escalation import EscalationInput, EscalationOutput
from app.schemas.simulator import ConversationTurn
from app.services.agents.escalation_risk import EscalationRiskMonitorAgent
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
                usage=SimpleNamespace(prompt_tokens=30, completion_tokens=20, total_tokens=50),
            )
            for p in payloads
        ]
        completions.create = AsyncMock(side_effect=responses)
    client.chat = SimpleNamespace(completions=completions)
    return GroqProvider(client=client), completions.create


@pytest.mark.asyncio
async def test_escalation_low_risk_conversation():
    payload = {
        "risk_score": 12.0,
        "risk_level": "low",
        "signals": [],
        "reasoning": "Customer is calm and asking a straightforward order status question.",
        "recommended_actions": ["Provide current tracking link and estimated delivery window."],
        "alert_triggered": False,
    }
    provider, _ = _make_mock_provider([payload])
    agent = EscalationRiskMonitorAgent(llm_provider=provider)

    analysis = IntentSentimentOutput(
        intent="Order status",
        sentiment="Neutral",
        emotional_state="Calm",
        frustration_level=1.5,
        satisfaction_trend="Stable",
    )
    output = await agent.assess_risk(
        EscalationInput(
            customer_message="Hi, could you share the tracking link for my order?",
            intent_sentiment=analysis,
        )
    )

    assert isinstance(output, EscalationOutput)
    assert output.risk_score == 12.0
    assert output.risk_level == "low"
    assert output.alert_triggered is False


@pytest.mark.asyncio
async def test_escalation_increasing_frustration_medium_to_high():
    payload = {
        "risk_score": 58.0,
        "risk_level": "medium",  # deliberately inconsistent with score=58 -> aligned to 'high' & alert=True
        "signals": ["repeated_follow_up", "rising_frustration"],
        "reasoning": "Frustration increased from prior turn and risk score climbed from 32.0 to 58.0.",
        "recommended_actions": [
            "Acknowledge the repeated delay directly",
            "Provide concrete refund timeline or escalation ticket",
        ],
        "alert_triggered": False,
    }
    provider, mock_create = _make_mock_provider([payload])
    agent = EscalationRiskMonitorAgent(llm_provider=provider)

    analysis = IntentSentimentOutput(
        intent="Refund request",
        sentiment="Negative",
        emotional_state="Frustrated",
        frustration_level=6.8,
        satisfaction_trend="Declining",
    )
    output = await agent.assess_risk(
        EscalationInput(
            customer_message="This is the second time I am asking about my refund!",
            conversation_history=[
                ConversationTurn(sender="customer", text="Where is my refund?", turn_number=1),
                ConversationTurn(sender="agent", text="Please wait a bit longer.", turn_number=1),
            ],
            intent_sentiment=analysis,
            previous_risk_scores=[32.0],
        )
    )

    assert output.risk_level == "high"
    assert output.alert_triggered is True
    user_prompt = mock_create.call_args.kwargs["messages"][1]["content"]
    assert "32.0" in user_prompt
    assert "Declining" in user_prompt


@pytest.mark.asyncio
async def test_escalation_strong_signals_critical_level():
    payload = {
        "risk_score": 88.0,
        "risk_level": "critical",
        "signals": ["supervisor_request", "chargeback_threat", "extreme_anger"],
        "reasoning": "Customer explicitly demanded a supervisor and threatened a credit card chargeback.",
        "recommended_actions": [
            "Escalate immediately to Tier-2 Billing Supervisor",
            "Acknowledge impact without defensiveness",
        ],
        "alert_triggered": True,
    }
    provider, _ = _make_mock_provider([payload])
    agent = EscalationRiskMonitorAgent(llm_provider=provider)

    analysis = IntentSentimentOutput(
        intent="Payment issue",
        sentiment="Negative",
        emotional_state="Angry",
        frustration_level=9.5,
        satisfaction_trend="Declining",
    )
    output = await agent.assess_risk(
        EscalationInput(
            customer_message="Transfer me to a supervisor now or I will file a chargeback!",
            intent_sentiment=analysis,
            previous_risk_scores=[45.0, 65.0],
        )
    )

    assert output.risk_score == 88.0
    assert output.risk_level == "critical"
    assert output.alert_triggered is True
    assert "supervisor_request" in output.signals


def test_escalation_structured_output_validation_rejects_bad_values():
    with pytest.raises(ValidationError):
        EscalationOutput(
            risk_score=105.0,  # > 100 invalid
            risk_level="critical",
            signals=[],
            reasoning="Too high",
            recommended_actions=["Escalate"],
        )

    with pytest.raises(ValidationError):
        EscalationOutput(
            risk_score=50.0,
            risk_level="extreme",  # not in low|medium|high|critical
            signals=[],
            reasoning="Bad level",
            recommended_actions=["Escalate"],
        )


@pytest.mark.asyncio
async def test_escalation_invalid_llm_output_raises_error():
    provider, mock_create = _make_mock_provider(["not json", {"risk_score": 50.0}])  # missing required fields
    agent = EscalationRiskMonitorAgent(llm_provider=provider)

    analysis = IntentSentimentOutput(
        intent="Delivery issue",
        sentiment="Negative",
        emotional_state="Frustrated",
        frustration_level=6.0,
        satisfaction_trend="Declining",
    )
    with pytest.raises(LLMResponseError):
        await agent.assess_risk(
            EscalationInput(customer_message="Still no package!", intent_sentiment=analysis)
        )
    assert mock_create.await_count == 2


@pytest.mark.asyncio
async def test_escalation_provider_failure_and_persistence(db_session):
    # 1. Provider failure records failed AgentRun
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    failing_provider, _ = _make_mock_provider(side_effect=groq.APITimeoutError(request=req))
    failing_agent = EscalationRiskMonitorAgent(llm_provider=failing_provider)

    sess = SessionModel(id="sess-esc-test", mode="manual", product_context="ShopNest", scenario="Billing")
    db_session.add(sess)
    db_session.flush()
    msg = Message(session_id=sess.id, sender="customer", text="Chargeback!", turn_number=1)
    db_session.add(msg)
    db_session.commit()

    analysis = IntentSentimentOutput(
        intent="Payment issue",
        sentiment="Negative",
        emotional_state="Angry",
        frustration_level=9.0,
        satisfaction_trend="Declining",
    )
    with pytest.raises(LLMTimeoutError):
        await failing_agent.assess_risk(
            EscalationInput(customer_message=msg.text, intent_sentiment=analysis),
            db=db_session,
            session_id=sess.id,
            message_id=msg.id,
        )

    failed_run = db_session.query(AgentRun).filter(
        AgentRun.message_id == msg.id,
        AgentRun.agent_name == "escalation_risk_monitor",
        AgentRun.status == "failed",
    ).first()
    assert failed_run is not None

    # 2. Successful assessment persists EscalationScore
    ok_provider, _ = _make_mock_provider([
        {
            "risk_score": 82.0,
            "risk_level": "critical",
            "signals": ["chargeback_threat"],
            "reasoning": "Explicit chargeback threat with 9.0/10 frustration.",
            "recommended_actions": ["Escalate to Billing Specialist"],
            "alert_triggered": True,
        }
    ])
    ok_agent = EscalationRiskMonitorAgent(llm_provider=ok_provider)
    output = await ok_agent.assess_risk(
        EscalationInput(customer_message=msg.text, intent_sentiment=analysis),
        db=db_session,
        session_id=sess.id,
        message_id=msg.id,
    )

    assert output.level if hasattr(output, "level") else output.risk_level == "critical"
    stored = db_session.query(EscalationScore).filter(EscalationScore.message_id == msg.id).first()
    assert stored is not None
    assert stored.score == 82.0
    assert stored.level == "critical"
    assert stored.alert_triggered is True
    assert "Escalate to Billing Specialist" in stored.recommended_action
