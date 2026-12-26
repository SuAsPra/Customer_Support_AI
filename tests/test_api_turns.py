import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
from app.api.v1.endpoints.session import get_turn_orchestrator
from app.main import app
from app.services.agents.coaching import CoachingAgent
from app.services.agents.escalation_risk import EscalationRiskMonitorAgent
from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
from app.services.agents.knowledge_recommendation import KnowledgeRecommendationAgent
from app.services.llm.groq_provider import GroqProvider
from app.services.llm.provider import LLMTimeoutError
from app.services.orchestration.turn_orchestrator import TurnOrchestrator
from app.services.rag.retriever import KnowledgeRetriever


def _make_mock_orchestrator(test_vector_store, embedding_service):
    async def fake_create(**kwargs):
        sys_msg = kwargs["messages"][0]["content"]
        if "Intent Classification" in sys_msg:
            payload = {"intent": "Delivery issue", "confidence": 0.93, "rationale": "Missing delivery"}
        elif "Sentiment & Emotional State" in sys_msg:
            payload = {
                "sentiment": "Negative",
                "emotional_state": "Frustrated",
                "frustration_level": 6.5,
                "satisfaction_trend": "Declining",
                "rationale": "Package marked delivered but missing",
            }
        elif "Coaching & Response Suggestion" in sys_msg:
            payload = {
                "suggested_reply": "I'm sorry your package hasn't shown up. Please check with neighbors and contact us within 48 hours if it still hasn't arrived.",
                "alternative_replies": [],
                "empathy_score": 8.8,
                "clarity_score": 9.0,
                "tone_score": 9.1,
                "accuracy_score": 9.0,
                "ownership_score": 8.6,
                "coaching_feedback": "Grounded in delivery policy.",
                "coaching_tips": [{"category": "empathy", "tip_text": "Validate customer concern first."}],
                "insufficient_knowledge": False,
                "knowledge_gap_note": None,
            }
        else:
            payload = {
                "risk_score": 52.0,
                "risk_level": "high",
                "signals": ["missing_delivered_package"],
                "reasoning": "Customer reports package marked delivered but missing.",
                "recommended_actions": ["Open Lost In Transit check"],
                "alert_triggered": True,
            }
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))],
            model="openai/gpt-oss-120b",
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15, total_tokens=35),
        )

    client = MagicMock()
    client.chat = SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=fake_create)))
    provider = GroqProvider(client=client)
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )
    return TurnOrchestrator(
        intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=provider),
        knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
        coaching_agent=CoachingAgent(llm_provider=provider),
        escalation_agent=EscalationRiskMonitorAgent(llm_provider=provider),
    )


def _sample_shipping_pdf() -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter)
    styles = getSampleStyleSheet()
    doc.build([
        Paragraph("1. Missing Delivered Packages", styles["Heading1"]),
        Paragraph(
            "If tracking shows delivered but your package is missing, check with neighbors and contact us within 48 hours for a Lost In Transit claim.",
            styles["BodyText"],
        ),
    ])
    return buf.getvalue()


def test_submit_message_list_messages_and_get_turn_detail(
    client, test_vector_store, embedding_service
):
    # Upload KB doc via existing endpoint
    up_res = client.post(
        "/api/kb/documents",
        files={"file": ("shipping_policy.pdf", _sample_shipping_pdf(), "application/pdf")},
        data={"doc_type": "pdf", "product_domain": "ecommerce"},
    )
    assert up_res.status_code == 201

    # Create manual session
    sess_res = client.post(
        "/api/sessions",
        json={
            "mode": "manual",
            "product_context": "ShopNest Delivery",
            "scenario": "Delivered but missing package",
        },
    )
    assert sess_res.status_code == 201
    session_id = sess_res.json()["id"]

    orchestrator = _make_mock_orchestrator(test_vector_store, embedding_service)
    app.dependency_overrides[get_turn_orchestrator] = lambda: orchestrator

    # 1. Submit customer message
    msg_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={
            "sender": "customer",
            "text": "Tracking says delivered, but my package is missing!",
            "product_domain": "ecommerce",
            "score_threshold": 0.30,
        },
    )
    assert msg_res.status_code == 201
    turn_data = msg_res.json()
    msg_id = turn_data["message"]["id"]
    assert turn_data["session_status"] == "active"
    assert turn_data["intent_sentiment"]["intent"] == "Delivery issue"
    assert turn_data["knowledge_recommendations"]["retrieval_status"] == "success"
    assert turn_data["coaching"]["tone_score"] == 9.1
    assert turn_data["escalation"]["risk_level"] == "high"
    assert len(turn_data["agent_executions"]) == 4

    # 2. Submit agent reply
    agent_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={"sender": "agent", "text": "I can help open a Lost In Transit claim right away."},
    )
    assert agent_res.status_code == 201
    assert agent_res.json()["message"]["sender"] == "agent"

    # 3. Retrieve chronological messages
    list_res = client.get(f"/api/sessions/{session_id}/messages")
    assert list_res.status_code == 200
    msgs = list_res.json()
    assert len(msgs) == 2
    assert msgs[0]["sender"] == "customer"
    assert msgs[0]["has_analysis"] is True
    assert msgs[0]["has_coaching"] is True
    assert msgs[0]["escalation_level"] == "high"
    assert msgs[0]["recommendation_count"] >= 1
    assert msgs[1]["sender"] == "agent"
    assert msgs[1]["has_analysis"] is False

    # 4. Retrieve individual turn detail
    detail_res = client.get(f"/api/sessions/{session_id}/turns/{msg_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["message"]["id"] == msg_id
    assert detail["analysis"]["intent"] == "Delivery issue"
    assert detail["recommendations"][0]["source"] == "shipping_policy.pdf"
    assert detail["coaching"]["tips"][0]["category"] == "empathy"
    assert detail["escalation"]["alert_triggered"] is True
    assert len(detail["agent_runs"]) == 4


def test_turn_api_invalid_ids_and_ownership_validation(
    client, test_vector_store, embedding_service
):
    # Nonexistent session
    assert client.post("/api/sessions/sess-missing/messages", json={"sender": "customer", "text": "Hi"}).status_code == 404
    assert client.get("/api/sessions/sess-missing/messages").status_code == 404
    assert client.get("/api/sessions/sess-missing/turns/1").status_code == 404

    # Create two sessions
    s1 = client.post("/api/sessions", json={"mode": "manual", "product_context": "A", "scenario": "S1"}).json()["id"]
    s2 = client.post("/api/sessions", json={"mode": "manual", "product_context": "B", "scenario": "S2"}).json()["id"]

    orchestrator = _make_mock_orchestrator(test_vector_store, embedding_service)
    app.dependency_overrides[get_turn_orchestrator] = lambda: orchestrator

    msg_res = client.post(
        f"/api/sessions/{s1}/messages",
        json={"sender": "customer", "text": "My package is missing!"},
    )
    s1_msg_id = msg_res.json()["message"]["id"]

    # Nonexistent message ID in s1
    assert client.get(f"/api/sessions/{s1}/turns/999999").status_code == 404

    # Ownership check: s1's message cannot be queried under s2
    cross_res = client.get(f"/api/sessions/{s2}/turns/{s1_msg_id}")
    assert cross_res.status_code == 404


def test_turn_api_orchestration_timeout_returns_504(client):
    sess_id = client.post(
        "/api/sessions",
        json={"mode": "manual", "product_context": "ShopNest", "scenario": "Timeout"},
    ).json()["id"]

    mock_orch = MagicMock()
    mock_orch.process_message = AsyncMock(side_effect=LLMTimeoutError("Groq timed out"))
    app.dependency_overrides[get_turn_orchestrator] = lambda: mock_orch

    res = client.post(
        f"/api/sessions/{sess_id}/messages",
        json={"sender": "customer", "text": "Hello?"},
    )
    assert res.status_code == 504


def test_complete_simulator_session_11_step_api_workflow(
    client, db_session, test_vector_store, embedding_service
):
    """
    End-to-end 11-step Milestone 2 audit test:
    simulator session -> customer msg 1 -> DB & endpoint checks -> agent reply ->
    customer msg 2 with conversation history verification.
    """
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

    # Upload KB policy
    up_res = client.post(
        "/api/kb/documents",
        files={"file": ("shipping_policy.pdf", _sample_shipping_pdf(), "application/pdf")},
        data={"doc_type": "pdf", "product_domain": "ecommerce"},
    )
    assert up_res.status_code == 201

    # Step 1: Create simulator session
    sess_res = client.post(
        "/api/sessions",
        json={
            "mode": "simulator",
            "product_context": "ShopNest E-Commerce",
            "scenario": "Package marked delivered but missing",
            "persona": "impatient",
            "emotional_progression": "frustrated -> reassured",
        },
    )
    assert sess_res.status_code == 201
    session_id = sess_res.json()["id"]

    orchestrator = _make_mock_orchestrator(test_vector_store, embedding_service)
    app.dependency_overrides[get_turn_orchestrator] = lambda: orchestrator

    # Step 2-6: Submit customer message 1 & verify all 4 agent outputs
    t1_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={
            "sender": "customer",
            "text": "Tracking says delivered, but there is no package at my door!",
            "product_domain": "ecommerce",
            "score_threshold": 0.30,
        },
    )
    assert t1_res.status_code == 201
    t1 = t1_res.json()
    m1_id = t1["message"]["id"]
    assert t1["intent_sentiment"]["intent"] == "Delivery issue"
    assert t1["knowledge_recommendations"]["retrieval_status"] == "success"
    assert t1["coaching"]["tone_score"] == 9.1
    assert t1["escalation"]["risk_level"] == "high"

    # Step 7: Verify all persisted database records and ID associations
    m1_row = db_session.query(Message).filter(Message.id == m1_id).first()
    assert m1_row is not None and m1_row.session_id == session_id and m1_row.turn_number == 1
    assert db_session.query(TurnAnalysis).filter(TurnAnalysis.message_id == m1_id).count() == 1
    assert db_session.query(Recommendation).filter(Recommendation.message_id == m1_id).count() >= 1
    fb = db_session.query(CoachingFeedback).filter(CoachingFeedback.message_id == m1_id).first()
    assert fb is not None
    assert db_session.query(CoachingTip).filter(CoachingTip.feedback_id == fb.id).count() == 1
    assert db_session.query(EscalationScore).filter(EscalationScore.message_id == m1_id).count() == 1
    assert db_session.query(AgentRun).filter(
        AgentRun.session_id == session_id, AgentRun.message_id == m1_id
    ).count() == 4

    # Step 8 & 9: Retrieve message list and turn detail
    list_1 = client.get(f"/api/sessions/{session_id}/messages").json()
    assert len(list_1) == 1 and list_1[0]["id"] == m1_id
    detail_1 = client.get(f"/api/sessions/{session_id}/turns/{m1_id}").json()
    assert detail_1["analysis"]["intent"] == "Delivery issue"
    assert detail_1["recommendations"][0]["source"] == "shipping_policy.pdf"

    # Step 10: Submit agent reply
    agent_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={"sender": "agent", "text": "I can open a Lost In Transit claim for you right away."},
    )
    assert agent_res.status_code == 201
    assert agent_res.json()["message"]["turn_number"] == 1

    # Step 11: Submit second customer message & verify chronological history + Turn 2 linkage
    t2_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={
            "sender": "customer",
            "text": "Okay, how long does the Lost In Transit claim take?",
            "product_domain": "ecommerce",
            "score_threshold": 0.30,
        },
    )
    assert t2_res.status_code == 201
    t2 = t2_res.json()
    m2_id = t2["message"]["id"]
    assert t2["message"]["turn_number"] == 2

    all_msgs = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [m["id"] for m in all_msgs] == [m1_id, agent_res.json()["message"]["id"], m2_id]
    assert [m["sender"] for m in all_msgs] == ["customer", "agent", "customer"]
    assert db_session.query(AgentRun).filter(
        AgentRun.session_id == session_id, AgentRun.message_id == m2_id
    ).count() == 4

    # Completed session must reject new messages (400)
    sess_row = db_session.query(SessionModel).filter(SessionModel.id == session_id).first()
    sess_row.status = "completed"
    db_session.commit()
    closed_res = client.post(
        f"/api/sessions/{session_id}/messages",
        json={"sender": "customer", "text": "One more question"},
    )
    assert closed_res.status_code == 400
