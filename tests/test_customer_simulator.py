import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import pytest
from app.api.v1.endpoints.session import get_customer_simulator_agent
from app.main import app
from app.schemas.simulator import ConversationTurn, SimulatorInput, SimulatorOutput
from app.services.agents.customer_simulator import CustomerSimulatorAgent
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.provider import (
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)


def _make_mock_provider(payloads):
    """Creates a GroqProvider backed by a mocked AsyncGroq client returning payloads in sequence."""
    responses = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=p if isinstance(p, str) else json.dumps(p)
                    )
                )
            ],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=25, completion_tokens=18, total_tokens=43),
        )
        for p in payloads
    ]
    client = MagicMock()
    completions = MagicMock()
    completions.create = AsyncMock(side_effect=responses)
    client.chat = SimpleNamespace(completions=completions)
    return GroqProvider(client=client), completions.create


@pytest.mark.asyncio
async def test_simulator_valid_output():
    expected = {
        "customer_message": "I ordered my product five days ago, but it still hasn't arrived.",
        "current_emotion": "frustrated",
        "turn_number": 1,
        "conversation_status": "ongoing",
    }
    provider, mock_create = _make_mock_provider([expected])
    agent = CustomerSimulatorAgent(llm_provider=provider)

    result = await agent.generate_turn(
        SimulatorInput(
            product_context="ShopNest e-commerce delivery",
            scenario="Order delayed beyond 5 days",
            persona="impatient",
            emotional_progression="frustrated -> angry if unresolved -> relieved",
            turn_number=1,
        )
    )

    assert isinstance(result, SimulatorOutput)
    assert result.customer_message == expected["customer_message"]
    assert result.current_emotion == "frustrated"
    assert result.turn_number == 1
    assert result.conversation_status == "ongoing"
    mock_create.assert_awaited_once()


@pytest.mark.asyncio
async def test_simulator_invalid_output_triggers_retry_and_fails():
    invalid_outputs = [
        {"customer_message": "", "current_emotion": "angry", "turn_number": 1, "conversation_status": "ongoing"},
        {"customer_message": "Still broken", "current_emotion": "angry", "turn_number": 1, "conversation_status": "invalid_enum"},
    ]
    provider, mock_create = _make_mock_provider(invalid_outputs)
    agent = CustomerSimulatorAgent(llm_provider=provider)

    with pytest.raises(LLMResponseError):
        await agent.generate_turn(
            SimulatorInput(
                product_context="ApexGear",
                scenario="Damaged headphones",
                persona="angry",
                turn_number=1,
            )
        )
    assert mock_create.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "persona,expected_phrase",
    [
        ("patient", "You are Patient"),
        ("impatient", "You are Impatient"),
        ("confused", "You are Confused"),
        ("angry", "You are Angry"),
    ],
)
async def test_simulator_persona_consistency_in_prompt(persona, expected_phrase):
    provider, mock_create = _make_mock_provider([
        {
            "customer_message": "Hello, I need help with my order.",
            "current_emotion": "concerned",
            "turn_number": 1,
            "conversation_status": "ongoing",
        }
    ])
    agent = CustomerSimulatorAgent(llm_provider=provider)

    await agent.generate_turn(
        SimulatorInput(
            product_context="ShopNest",
            scenario="Order missing",
            persona=persona,
            turn_number=1,
        )
    )

    sent_messages = mock_create.call_args.kwargs["messages"]
    system_prompt = sent_messages[0]["content"]
    user_prompt = sent_messages[1]["content"]
    assert expected_phrase in system_prompt
    assert f"Customer Persona: {persona}" in user_prompt


@pytest.mark.asyncio
async def test_simulator_scenario_consistency_and_no_policy_invention_constraint():
    provider, mock_create = _make_mock_provider([
        {
            "customer_message": "My ApexPro headphones show a blinking red LED and won't turn on.",
            "current_emotion": "worried",
            "turn_number": 1,
            "conversation_status": "ongoing",
        }
    ])
    agent = CustomerSimulatorAgent(llm_provider=provider)

    await agent.generate_turn(
        SimulatorInput(
            product_context="ApexGear Wireless Audio",
            scenario="ApexPro headphones fail to power on with blinking red LED",
            persona="confused",
            emotional_progression="worried -> reassured if clear steps provided",
            turn_number=1,
        )
    )

    sent_messages = mock_create.call_args.kwargs["messages"]
    system_prompt = sent_messages[0]["content"]
    user_prompt = sent_messages[1]["content"]
    assert "NEVER invent company policies" in system_prompt
    assert "ApexGear Wireless Audio" in user_prompt
    assert "ApexPro headphones fail to power on with blinking red LED" in user_prompt
    assert "worried -> reassured if clear steps provided" in user_prompt


@pytest.mark.asyncio
async def test_simulator_conversation_history_handling():
    provider, mock_create = _make_mock_provider([
        {
            "customer_message": "Okay, I checked the cable and it's still blinking red. What next?",
            "current_emotion": "slightly frustrated",
            "turn_number": 2,
            "conversation_status": "ongoing",
        }
    ])
    agent = CustomerSimulatorAgent(llm_provider=provider)

    history = [
        ConversationTurn(sender="customer", text="My headphones won't turn on.", turn_number=1),
        ConversationTurn(sender="agent", text="Could you try plugging in a 5V/2A USB-C charger?", turn_number=1),
    ]

    result = await agent.generate_turn(
        SimulatorInput(
            product_context="ApexGear",
            scenario="Headphones not turning on",
            persona="patient",
            emotional_progression="neutral -> slightly frustrated -> satisfied",
            conversation_history=history,
            turn_number=2,
        )
    )

    assert result.turn_number == 2
    sent_messages = mock_create.call_args.kwargs["messages"]
    user_prompt = sent_messages[1]["content"]
    assert "[Turn 1] Customer: My headphones won't turn on." in user_prompt
    assert "[Turn 1] Agent: Could you try plugging in a 5V/2A USB-C charger?" in user_prompt


def test_simulate_endpoint_multi_turn_and_completion(client):
    provider, _ = _make_mock_provider([
        {
            "customer_message": "I was charged twice for my subscription!",
            "current_emotion": "frustrated",
            "turn_number": 1,
            "conversation_status": "ongoing",
        },
        {
            "customer_message": "Thanks for confirming the refund timeline, that helps!",
            "current_emotion": "relieved",
            "turn_number": 2,
            "conversation_status": "ended",
        },
    ])
    simulator = CustomerSimulatorAgent(llm_provider=provider)
    app.dependency_overrides[get_customer_simulator_agent] = lambda: simulator

    # Create simulator session
    create_res = client.post(
        "/api/sessions",
        json={
            "mode": "simulator",
            "product_context": "ShopNest Subscription",
            "scenario": "Customer charged twice for monthly subscription",
            "persona": "impatient",
            "emotional_progression": "frustrated -> relieved",
        },
    )
    assert create_res.status_code == 201
    session_id = create_res.json()["id"]

    # Turn 1 (opening customer message)
    t1_res = client.post(f"/api/sessions/{session_id}/simulate")
    assert t1_res.status_code == 201
    t1_data = t1_res.json()
    assert t1_data["turn_number"] == 1
    assert t1_data["session_status"] == "active"
    assert t1_data["conversation_status"] == "ongoing"

    # Turn 2 (after agent reply)
    t2_res = client.post(
        f"/api/sessions/{session_id}/simulate",
        json={"agent_reply": "I apologize for the duplicate charge and have initiated a refund."},
    )
    assert t2_res.status_code == 201
    t2_data = t2_res.json()
    assert t2_data["turn_number"] == 2
    assert t2_data["conversation_status"] == "ended"
    assert t2_data["session_status"] == "completed"


def test_simulate_endpoint_rejects_manual_session(client):
    create_res = client.post(
        "/api/sessions",
        json={
            "mode": "manual",
            "product_context": "ShopNest",
            "scenario": "Manual live conversation",
        },
    )
    session_id = create_res.json()["id"]

    res = client.post(f"/api/sessions/{session_id}/simulate")
    assert res.status_code == 400
    assert "mode='simulator'" in res.json()["detail"]


def test_simulate_endpoint_error_mapping(client):
    create_res = client.post(
        "/api/sessions",
        json={
            "mode": "simulator",
            "product_context": "ShopNest",
            "scenario": "Billing question",
            "persona": "patient",
        },
    )
    session_id = create_res.json()["id"]

    for exc, expected_code in [
        (LLMTimeoutError("timed out"), 504),
        (LLMRateLimitError("rate limited"), 429),
        (LLMAuthenticationError("bad key"), 502),
    ]:
        mock_sim = MagicMock()
        mock_sim.generate_turn_from_session = AsyncMock(side_effect=exc)
        app.dependency_overrides[get_customer_simulator_agent] = lambda s=mock_sim: s

        res = client.post(f"/api/sessions/{session_id}/simulate")
        assert res.status_code == expected_code
