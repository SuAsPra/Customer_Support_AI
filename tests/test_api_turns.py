from app.api.v1.endpoints.turns import get_turn_pipeline
from app.schemas.agents import (
    KnowledgeRecommendationOutput,
    SimulatorOutput,
    TurnAnalysisOutput,
)
from app.models.session import Message, Session
from app.services.agents.turn_pipeline import TurnPipeline
from sqlalchemy.orm import Session as DBSession


class FakeSimulator:
    def __init__(self):
        self.last_session_id = ""
        self.last_history: list[Message] = []
        self.last_turn_number = 0

    async def generate_next_message(
        self, session: Session, history: list[Message], turn_number: int
    ) -> SimulatorOutput:
        self.last_session_id = session.id
        self.last_history = history
        self.last_turn_number = turn_number
        return SimulatorOutput(
            customer_message="My refund still has not arrived.",
            current_emotion="frustrated",
            conversation_state="continuing",
        )


class FakeSentimentAgent:
    def __init__(self):
        self.input_history: list[dict] = []
        self.input_message = ""
        self.previous_frustration_levels: list[int] = []
        self.product_context = ""

    async def analyze(
        self,
        *,
        current_message: str,
        history: list[dict],
        previous_frustration_levels: list[int],
        product_context: str,
    ) -> TurnAnalysisOutput:
        self.input_history = history
        self.input_message = current_message
        self.previous_frustration_levels = previous_frustration_levels
        self.product_context = product_context
        return TurnAnalysisOutput(
            intent="refund_status",
            emotion="frustrated",
            frustration_level=6,
            satisfaction_trend="declining",
            confidence=0.9,
            reasoning="The customer says the refund has not arrived.",
        )


class FakeKnowledgeAgent:
    def __init__(self):
        self.last_context: tuple[str, list[dict], str, str] = ("", [], "", "")
        self.last_db: DBSession | None = None

    async def recommend(
        self,
        *,
        db: DBSession,
        current_message: str,
        history: list[dict],
        product_context: str,
        scenario: str,
    ) -> KnowledgeRecommendationOutput:
        self.last_context = (
            current_message,
            history,
            product_context,
            scenario,
        )
        self.last_db = db
        return KnowledgeRecommendationOutput(
            query_used="refund not arrived",
            recommendations=[],
            no_relevant_result=True,
        )


def test_process_manual_turn_and_save_agent_reply(client):
    sentiment = FakeSentimentAgent()
    knowledge = FakeKnowledgeAgent()
    app = client.app
    app.dependency_overrides[get_turn_pipeline] = lambda: TurnPipeline(
        simulator=FakeSimulator(),
        sentiment_agent=sentiment,
        knowledge_agent=knowledge,
    )
    session_response = client.post(
        "/api/sessions",
        json={
            "mode": "manual",
            "product_context": "ShopNest ecommerce",
            "scenario": "Customer is waiting for a refund.",
        },
    )
    session_id = session_response.json()["id"]

    turn_response = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"customer_message": "My refund still has not arrived."},
    )
    assert turn_response.status_code == 200
    turn = turn_response.json()
    assert turn["analysis"]["intent"] == "refund_status"
    assert turn["knowledge"]["no_relevant_result"] is True
    assert turn["intended_emotion"] is None
    assert turn["message_id"] > 0
    assert knowledge.last_db is not None

    reply_response = client.post(
        f"/api/sessions/{session_id}/messages/{turn['message_id']}/reply",
        json={"text": "I can check the refund status for you."},
    )
    assert reply_response.status_code == 201
    assert reply_response.json()["turn_number"] == turn["turn_number"]

    duplicate_reply = client.post(
        f"/api/sessions/{session_id}/messages/{turn['message_id']}/reply",
        json={"text": "A second reply"},
    )
    assert duplicate_reply.status_code == 409


def test_simulator_reference_emotion_is_not_sent_to_sentiment_agent(client):
    simulator = FakeSimulator()
    sentiment = FakeSentimentAgent()
    app = client.app
    app.dependency_overrides[get_turn_pipeline] = lambda: TurnPipeline(
        simulator=simulator,
        sentiment_agent=sentiment,
        knowledge_agent=FakeKnowledgeAgent(),
    )
    session_response = client.post(
        "/api/sessions",
        json={
            "mode": "simulator",
            "product_context": "ShopNest ecommerce",
            "scenario": "Customer is waiting for a refund.",
            "persona": "impatient",
        },
    )
    session_id = session_response.json()["id"]

    turn_response = client.post(f"/api/sessions/{session_id}/turns", json={})
    assert turn_response.status_code == 200
    turn = turn_response.json()
    assert turn["intended_emotion"] == "frustrated"
    assert turn["analysis"]["emotion"] == "frustrated"
    assert sentiment.input_history == []

    client.post(
        f"/api/sessions/{session_id}/messages/{turn['message_id']}/reply",
        json={"text": "I will check this for you."},
    )
    second_turn = client.post(f"/api/sessions/{session_id}/turns", json={})
    assert second_turn.status_code == 200
    assert sentiment.input_history == [
        {"sender": "customer", "text": "My refund still has not arrived."},
        {"sender": "agent", "text": "I will check this for you."},
    ]
    assert simulator.last_history[-1].sender == "agent"
    assert simulator.last_turn_number == 2
