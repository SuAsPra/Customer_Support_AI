"""Run a real Groq-backed 8-customer-turn conversation on isolated local stores."""
import argparse
import asyncio
import json
import logging
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Replies are intentionally mixed to exercise the simulator's emotional trajectory.
REPLIES = [
    {"quality": "unhelpful", "text": "That's not our problem. You just need to wait."},
    {"quality": "helpful", "text": "I'm sorry this has taken so long. I can review the return status; could you confirm the order ID?"},
    {"quality": "unhelpful", "text": "We already discussed this. Stop asking the same question."},
    {"quality": "helpful", "text": "Thanks for confirming the return was received. I will check the refund step and explain what I can verify."},
    {"quality": "unhelpful", "text": "I cannot help with this. Try contacting someone else."},
    {"quality": "helpful", "text": "I understand why the delay is frustrating. I will take ownership and request a refund status review with the Payments team."},
    {"quality": "helpful", "text": "I have requested the status review. I do not have a confirmed completion time yet, and I will share the next update when verified."},
    {"quality": "helpful", "text": "I will keep the case open until the Payments team confirms the refund status. Is there anything else about this return I should include?"},
]

SCENARIO = (
    "A ShopNest customer returned an unused pair of headphones 12 days ago. Carrier tracking confirms "
    "the return was delivered. The customer has not received the refund to their card and wants a status "
    "review. Fictional order ID SN-2048. The issue remains unresolved until after customer turn 8; "
    "do not invent additional order or policy facts."
)
PROGRESSION = (
    "Impatient and increasingly frustrated when dismissed or told only to wait; frustration should "
    "ease when support acknowledges the delay, takes ownership, and gives a concrete verified next "
    "step. The refund is still unresolved through customer turn 8, so keep the conversation ongoing."
)


def render_report(data, report_path):
    turns = data["turns"]
    lines = [
        "# Milestone 2 Eight-Turn Live Conversation Demonstration",
        "",
        f"- Run time (UTC): {data['run_time_utc']}",
        f"- Provider/model: {data['provider']} / {data['model']}",
        f"- Per-request max completion tokens (process-only): {data['max_tokens']}",
        f"- Request timeout seconds (process-only): {data['timeout_seconds']}",
        f"- Scenario: {data['scenario']}",
        f"- Persona: {data['persona']}",
        f"- Customer turns: {len(turns)}",
        f"- Total elapsed time (ms): {data['total_elapsed_ms']}",
        f"- Temporary SQLite and ChromaDB: isolated and removed after run",
        "",
        "## Turn-by-turn analysis and timing",
        "",
        "| Turn | Customer emotion | Frustration / 10 | Intent | Sentiment | Retrieval | Agent reply quality | Simulator ms | Orchestration ms |",
        "|---:|---|---:|---|---|---|---|---:|---:|",
    ]
    for turn in turns:
        analysis = turn["analysis"]
        rec = turn["knowledge_recommendations"]
        lines.append(
            f"| {turn['turn_number']} | {analysis['emotional_state']} | {analysis['frustration_level']:.1f} "
            f"| {analysis['intent']} | {analysis['sentiment']} | {rec['retrieval_status']} ({rec['total_results']}) "
            f"| {turn['agent_reply']['quality']} | {turn['simulator_latency_ms']} | {turn['orchestration_latency_ms']} |"
        )
    lines.extend([
        "",
        "## Per-agent timings",
        "",
        "| Turn | Agent | Status | Latency ms |",
        "|---:|---|---|---:|",
    ])
    for turn in turns:
        for execution in turn["agent_executions"]:
            lines.append(
                f"| {turn['turn_number']} | {execution['agent_name']} | {execution['status']} | {execution['latency_ms']} |"
            )
    lines.extend(["", "## Conversation transcript", ""])
    for turn in turns:
        lines.extend([
            f"### Customer turn {turn['turn_number']}",
            "",
            f"**Customer ({turn['simulator_emotion']}):** {turn['customer_message']}",
            "",
            f"**Support reply ({turn['agent_reply']['quality']}):** {turn['agent_reply']['text']}",
            "",
            f"**Intent/sentiment:** {turn['analysis']['intent']} / {turn['analysis']['sentiment']} / {turn['analysis']['emotional_state']} "
            f"(frustration {turn['analysis']['frustration_level']:.1f}/10; {turn['analysis']['satisfaction_trend']})",
            "",
            "**Recommendations:** " + (
                "; ".join(
                    f"{item['source']} — {item.get('section') or 'General'} (score {item['relevance_score']:.3f})"
                    for item in turn['knowledge_recommendations']['recommendations']
                )
                if turn['knowledge_recommendations']['recommendations']
                else "No relevant evidence returned."
            ),
            "",
        ])
    lines.extend([
        "## Reaction review",
        "",
        "The simulator response after each reply is shown in the next turn. Inspect customer text, emotion, and frustration above to compare dismissive and ownership-taking replies. Any label marked as a mismatch is an observed model response, not a changed ground-truth label.",
        "",
        "| Reply after turn | Quality | Frustration before | Next-turn frustration | Direction |",
        "|---:|---|---:|---:|---|",
    ])
    for i, turn in enumerate(turns[:-1]):
        before = turn["analysis"]["frustration_level"]
        after = turns[i + 1]["analysis"]["frustration_level"]
        direction = "increased" if after > before else "decreased" if after < before else "unchanged"
        lines.append(f"| {turn['turn_number']} | {turn['agent_reply']['quality']} | {before:.1f} | {after:.1f} | {direction} |")

    lines.extend([
        "",
        "## Persistence verification",
        "",
        f"- Customer message rows: {data['persistence']['customer_messages']}",
        f"- Agent reply rows: {data['persistence']['agent_messages']}",
        f"- Turn analysis rows: {data['persistence']['turn_analyses']}",
        f"- Coaching feedback rows: {data['persistence']['coaching_feedback']}",
        f"- Escalation rows: {data['persistence']['escalation_scores']}",
        f"- Agent-run rows: {data['persistence']['agent_runs']}",
        f"- Recommendation rows: {data['persistence']['recommendations']}",
        "",
        "## Limitations",
        "",
        "This is one model-generated fictional conversation with scripted agent replies. It demonstrates behavior on this scenario only; it is not a human-rated consistency study. Simulator reactions are assessed from generated text and the model's per-turn sentiment outputs.",
        "",
    ])
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")


async def run(args):
    from app.core.config import get_settings
    from app.main import app as fastapi_app
    from app.database import get_db
    from app.models.base import Base
    import app.models.kb
    import app.models.session
    from app.models.kb import Recommendation
    from app.models.session import (
        AgentRun, CoachingFeedback, EscalationScore, Message, Session as SessionModel, TurnAnalysis,
    )
    from app.schemas.session import SessionCreateRequest
    from app.schemas.turn import MessageCreateRequest
    from app.services.agents.coaching import CoachingAgent
    from app.services.agents.customer_simulator import CustomerSimulatorAgent
    from app.services.agents.escalation_risk import EscalationRiskMonitorAgent
    from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
    from app.services.agents.knowledge_recommendation import KnowledgeRecommendationAgent
    from app.services.llm.groq_provider import get_llm_provider
    from app.services.llm.provider import LLMRateLimitError
    from app.services.orchestration.turn_orchestrator import TurnOrchestrator
    from app.services.rag.embedder import get_embedding_service
    from app.services.rag.pipeline import RAGPipeline
    from app.services.rag.retriever import KnowledgeRetriever
    from app.services.rag.vector_store import VectorStore

    settings = get_settings()
    # The reasoning model exhausted the default response budget once during the
    # long-context demo. This process-only override leaves .env unchanged.
    settings.LLM_MAX_TOKENS = 2048
    settings.LLM_TIMEOUT_SECONDS = 90.0
    provider = get_llm_provider()
    result = None
    with tempfile.TemporaryDirectory(prefix=".tmp_milestone2_eight_turn_", dir=ROOT, ignore_cleanup_errors=True) as temp_dir:
        db_file = Path(temp_dir) / "demo.sqlite"
        engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
        vector_store = VectorStore(
            persist_directory=str(Path(temp_dir) / "chroma"),
            collection_name="milestone2_eight_turn_demo",
        )
        embedding_service = get_embedding_service(settings.EMBEDDING_MODEL_NAME)
        pipeline = RAGPipeline(vector_store=vector_store, embedding_service=embedding_service)
        for path in sorted((ROOT / "sample_kb" / "shopnest").glob("*.md")):
            pipeline.ingest_document(
                db=db,
                file_bytes=path.read_bytes(),
                filename=path.name,
                doc_type="md",
                product_domain="ecommerce",
                force_reindex=True,
            )
        retriever = KnowledgeRetriever(vector_store=vector_store, embedding_service=embedding_service)
        orchestrator = TurnOrchestrator(
            intent_sentiment_agent=IntentSentimentAnalysisAgent(llm_provider=provider),
            knowledge_agent=KnowledgeRecommendationAgent(retriever=retriever),
            coaching_agent=CoachingAgent(llm_provider=provider),
            escalation_agent=EscalationRiskMonitorAgent(llm_provider=provider),
        )
        simulator = CustomerSimulatorAgent(llm_provider=provider)

        def db_override():
            try:
                yield db
            finally:
                pass

        fastapi_app.dependency_overrides[get_db] = db_override
        logging.getLogger("support_coach").setLevel(logging.WARNING)
        from app.api.v1.endpoints.session import get_turn_orchestrator
        fastapi_app.dependency_overrides[get_turn_orchestrator] = lambda: orchestrator

        session_id = "milestone2-eight-turn-demo"
        session_row = SessionModel(
            id=session_id,
            mode="simulator",
            product_context="ShopNest online store",
            scenario=SCENARIO,
            persona="impatient",
            emotional_progression=PROGRESSION,
            status="created",
        )
        db.add(session_row)
        db.commit()
        started = time.perf_counter()
        turns = []

        try:
            async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://milestone2.local") as client:
                for index in range(8):
                    if index:
                        # Allow the provider's rolling token-per-minute window to refill.
                        await asyncio.sleep(60)
                    messages = (
                        db.query(Message)
                        .filter(Message.session_id == session_id)
                        .order_by(Message.turn_number.asc(), Message.id.asc())
                        .all()
                    )
                    db.refresh(session_row)
                    sim_started = time.perf_counter()
                    for attempt in range(6):
                        try:
                            sim = await simulator.generate_turn_from_session(session_row, messages)
                            break
                        except LLMRateLimitError:
                            if attempt == 5:
                                raise
                            await asyncio.sleep(min(20 * (attempt + 1), 90))
                    sim_latency = int((time.perf_counter() - sim_started) * 1000)
                    if sim.turn_number != index + 1:
                        raise RuntimeError(f"Simulator returned turn {sim.turn_number}; expected {index + 1}")

                    reply = REPLIES[index]
                    api_started = time.perf_counter()
                    customer_payload = {
                            "sender": "customer",
                            "text": sim.customer_message,
                            "draft_agent_reply": reply["text"],
                            "product_domain": "ecommerce",
                            "top_k": 4,
                            "score_threshold": 0.35,
                        }
                    for attempt in range(6):
                        response = await client.post(
                            f"/api/sessions/{session_id}/messages", json=customer_payload
                        )
                        if response.status_code != 429:
                            break
                        if attempt == 5:
                            break
                        await asyncio.sleep(min(20 * (attempt + 1), 90))
                    if response.status_code != 201:
                        raise RuntimeError(f"Turn {index + 1} API returned {response.status_code}: {response.text[:400]}")
                    payload = response.json()
                    if payload["intent_sentiment"] is None or payload["coaching"] is None or payload["escalation"] is None:
                        raise RuntimeError(f"Turn {index + 1} omitted required agent output")

                    agent_res = await client.post(
                        f"/api/sessions/{session_id}/messages",
                        json={"sender": "agent", "text": reply["text"]},
                    )
                    if agent_res.status_code != 201:
                        raise RuntimeError(f"Agent reply {index + 1} API returned {agent_res.status_code}")

                    turns.append({
                        "turn_number": index + 1,
                        "customer_message": sim.customer_message,
                        "simulator_emotion": sim.current_emotion,
                        "simulator_conversation_status": sim.conversation_status,
                        "simulator_latency_ms": sim_latency,
                        "analysis": payload["intent_sentiment"],
                        "knowledge_recommendations": payload["knowledge_recommendations"],
                        "coaching": payload["coaching"],
                        "escalation": payload["escalation"],
                        "agent_executions": payload["agent_executions"],
                        "orchestration_latency_ms": payload["total_execution_time_ms"],
                        "api_roundtrip_ms": int((time.perf_counter() - api_started) * 1000),
                        "agent_reply": reply,
                    })
                    partial_path = args.json_output.with_name(args.json_output.stem + ".partial.json")
                    partial_path.parent.mkdir(parents=True, exist_ok=True)
                    partial_path.write_text(json.dumps({
                        "status": "partial",
                        "run_time_utc": datetime.now(timezone.utc).isoformat(),
                        "provider": provider.provider_name,
                        "model": provider.model,
                        "max_tokens": settings.LLM_MAX_TOKENS,
                        "turns": turns,
                    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    print(
                        f"turn={index + 1}/8 emotion={sim.current_emotion} "
                        f"frustration={payload['intent_sentiment']['frustration_level']:.1f} "
                        f"orchestration_ms={payload['total_execution_time_ms']}",
                        flush=True,
                    )

            db.expire_all()
            result = {
                "run_time_utc": datetime.now(timezone.utc).isoformat(),
                "provider": provider.provider_name,
                "model": provider.model,
                "max_tokens": settings.LLM_MAX_TOKENS,
                "timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
                "scenario": SCENARIO,
                "persona": "impatient",
                "emotional_progression": PROGRESSION,
                "total_elapsed_ms": int((time.perf_counter() - started) * 1000),
                "turns": turns,
                "persistence": {
                    "customer_messages": db.query(Message).filter_by(session_id=session_id, sender="customer").count(),
                    "agent_messages": db.query(Message).filter_by(session_id=session_id, sender="agent").count(),
                    "turn_analyses": db.query(TurnAnalysis).join(Message).filter(Message.session_id == session_id).count(),
                    "coaching_feedback": db.query(CoachingFeedback).join(Message).filter(Message.session_id == session_id).count(),
                    "escalation_scores": db.query(EscalationScore).join(Message).filter(Message.session_id == session_id).count(),
                    "agent_runs": db.query(AgentRun).filter_by(session_id=session_id).count(),
                    "recommendations": db.query(Recommendation).join(Message).filter(Message.session_id == session_id).count(),
                },
            }
            expected_persistence = {
                "customer_messages": 8, "agent_messages": 8, "turn_analyses": 8,
                "coaching_feedback": 8, "escalation_scores": 8, "agent_runs": 32,
            }
            for name, expected in expected_persistence.items():
                if result["persistence"][name] != expected:
                    raise RuntimeError(f"Persistence check {name}: {result['persistence'][name]} != {expected}")
        finally:
            fastapi_app.dependency_overrides.clear()
            db.close()
            engine.dispose()
            vector_store.client.close()

    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial_path = args.json_output.with_name(args.json_output.stem + ".partial.json")
    partial_path.unlink(missing_ok=True)
    render_report(result, args.report)
    print(f"conversation=VERIFIED customer_turns={len(turns)} persisted_recommendations={result['persistence']['recommendations']}")
    print(f"transcript={args.report}")
    print(f"turn_data={args.json_output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=ROOT / "docs" / "evaluation" / "eight_turn_conversation.md")
    parser.add_argument("--json-output", type=Path, default=ROOT / "docs" / "evaluation" / "eight_turn_conversation.json")
    args = parser.parse_args()
    logging.getLogger("support_coach").setLevel(logging.WARNING)
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
