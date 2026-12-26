import uuid
import json
import logging
from typing import List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, UploadFile, File, Form, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.kb import KBChunk, KBDocument, Recommendation
from app.models.session import (
    AgentRun,
    CoachingFeedback,
    CoachingTip,
    EscalationScore,
    Message as MessageModel,
    Session as SessionModel,
    ReplayTranscript,
    TurnAnalysis,
)
from app.schemas.session import SessionCreateRequest, SessionResponse, ReplayTranscriptResponse
from app.schemas.simulator import SimulateTurnRequest, SimulateTurnResponse
from app.schemas.turn import (
    AgentExecutionInfo,
    MessageCreateRequest,
    MessageSummary,
    SessionMessageItem,
    TurnDetailResponse,
    TurnPipelineResult,
)
from app.services.agents.customer_simulator import CustomerSimulatorAgent
from app.services.llm.provider import (
    LLMAuthenticationError,
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.services.orchestration.turn_orchestrator import OrchestrationError, TurnOrchestrator
from app.services.rag.retriever import RetrievalError

logger = logging.getLogger("support_coach.api.session")

router = APIRouter(prefix="/sessions", tags=["Session Configuration"])


def get_customer_simulator_agent() -> CustomerSimulatorAgent:
    """Dependency provider for CustomerSimulatorAgent."""
    return CustomerSimulatorAgent()


def get_turn_orchestrator() -> TurnOrchestrator:
    """Dependency provider for TurnOrchestrator."""
    return TurnOrchestrator()

@router.post(
    "",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new support coaching session"
)
def create_session(
    request: SessionCreateRequest,
    db: Session = Depends(get_db)
):
    """
    Creates and configures a coaching session:
    - Supports Simulator, Manual, or Replay modes
    - Validates mode-specific context (persona, emotional progression)
    - Generates unique session_id (e.g., sess-xxxxxxxx)
    """
    session_id = f"sess-{uuid.uuid4().hex[:12]}"
    new_session = SessionModel(
        id=session_id,
        mode=request.mode,
        product_context=request.product_context,
        scenario=request.scenario,
        persona=request.persona,
        emotional_progression=request.emotional_progression,
        status="created"
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    logger.info("Created session '%s' (mode: %s)", session_id, request.mode)
    return new_session

@router.get(
    "/{session_id}",
    response_model=SessionResponse,
    summary="Get coaching session details by ID"
)
def get_session(
    session_id: str,
    db: Session = Depends(get_db)
):
    """Retrieves session configuration and status by session_id."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found."
        )
    return session

@router.get(
    "",
    response_model=List[SessionResponse],
    summary="List all coaching sessions"
)
def list_sessions(
    mode: Optional[str] = None,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Lists coaching sessions with optional filtering by mode and status."""
    query = db.query(SessionModel)
    if mode:
        query = query.filter(SessionModel.mode == mode)
    if status_filter:
        query = query.filter(SessionModel.status == status_filter)
    return query.order_by(SessionModel.created_at.desc()).all()

@router.post(
    "/{session_id}/transcript",
    response_model=ReplayTranscriptResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload replay transcript for Replay mode"
)
def upload_replay_transcript(
    session_id: str,
    file: UploadFile = File(..., description="Transcript file (TXT or JSON)"),
    db: Session = Depends(get_db)
):
    """Uploads a customer-agent dialogue transcript for Replay mode playback."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found."
        )
    if session.mode != "replay":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Session '{session_id}' has mode '{session.mode}'. Transcripts can only be uploaded for 'replay' sessions."
        )

    try:
        raw_bytes = file.file.read()
        raw_content = raw_bytes.decode("utf-8")
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to read transcript: {str(e)}")

    # Count messages (JSON array or line-by-line format)
    message_count = 0
    filename_lower = (file.filename or "").lower()
    file_format = "json" if filename_lower.endswith(".json") else "txt"

    if file_format == "json":
        try:
            data = json.loads(raw_content)
            message_count = len(data) if isinstance(data, list) else len(data.get("messages", []))
        except Exception:
            message_count = len([l for l in raw_content.splitlines() if l.strip()])
    else:
        message_count = len([l for l in raw_content.splitlines() if l.strip()])

    # Replace existing transcript if present
    existing = db.query(ReplayTranscript).filter(ReplayTranscript.session_id == session_id).first()
    if existing:
        existing.filename = file.filename or "transcript.txt"
        existing.file_format = file_format
        existing.raw_content = raw_content
        existing.message_count = message_count
        db.commit()
        db.refresh(existing)
        return existing

    transcript = ReplayTranscript(
        session_id=session_id,
        filename=file.filename or "transcript.txt",
        file_format=file_format,
        raw_content=raw_content,
        message_count=message_count
    )
    db.add(transcript)
    db.commit()
    db.refresh(transcript)
    return transcript


@router.post(
    "/{session_id}/simulate",
    response_model=SimulateTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate the next simulated customer turn for a Simulator session",
)
async def simulate_customer_turn(
    session_id: str,
    request: Optional[SimulateTurnRequest] = Body(default=None),
    db: Session = Depends(get_db),
    simulator: CustomerSimulatorAgent = Depends(get_customer_simulator_agent),
):
    """
    Generates one realistic customer message for a Simulator-mode session:
    - Optionally persists an incoming support agent reply before generating the next turn
    - Calls CustomerSimulatorAgent via the configured LLM provider
    - Persists the simulated customer message and updates session status
    """
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )
    if session.mode != "simulator":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Session '{session_id}' has mode '{session.mode}'. Simulation requires mode='simulator'.",
        )
    if session.status in ("completed", "abandoned"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Session '{session_id}' is already '{session.status}'.",
        )

    existing_messages = (
        db.query(MessageModel)
        .filter(MessageModel.session_id == session_id)
        .order_by(MessageModel.turn_number.asc(), MessageModel.id.asc())
        .all()
    )

    if request and request.agent_reply and request.agent_reply.strip():
        customer_turns = [m.turn_number for m in existing_messages if m.sender == "customer"]
        agent_turns = {m.turn_number for m in existing_messages if m.sender == "agent"}
        target_agent_turn = max(customer_turns) if customer_turns else 1
        while target_agent_turn in agent_turns:
            target_agent_turn += 1
        agent_msg = MessageModel(
            session_id=session_id,
            sender="agent",
            text=request.agent_reply.strip(),
            turn_number=target_agent_turn,
        )
        db.add(agent_msg)
        db.flush()
        existing_messages.append(agent_msg)

    try:
        sim_output = await simulator.generate_turn_from_session(session, existing_messages)
    except LLMAuthenticationError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMTimeoutError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except (LLMResponseError, LLMError) as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    customer_msg = MessageModel(
        session_id=session_id,
        sender="customer",
        text=sim_output.customer_message,
        turn_number=sim_output.turn_number,
    )
    db.add(customer_msg)
    session.status = "completed" if sim_output.conversation_status == "ended" else "active"
    db.commit()
    db.refresh(customer_msg)

    return SimulateTurnResponse(
        session_id=session.id,
        session_status=session.status,
        message_id=customer_msg.id,
        customer_message=sim_output.customer_message,
        current_emotion=sim_output.current_emotion,
        turn_number=sim_output.turn_number,
        conversation_status=sim_output.conversation_status,
    )


@router.post(
    "/{session_id}/messages",
    response_model=TurnPipelineResult,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a customer or agent message and run turn coaching orchestration",
)
async def submit_session_message(
    session_id: str,
    request: MessageCreateRequest,
    db: Session = Depends(get_db),
    orchestrator: TurnOrchestrator = Depends(get_turn_orchestrator),
):
    """
    Persists a customer or agent message and, for customer messages, runs the
    per-turn multi-agent pipeline (Intent & Sentiment + RAG Retrieval, then
    Coaching + Escalation Risk) and persists all outputs.
    """
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )
    if session.status in ("completed", "abandoned"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Session '{session_id}' is already '{session.status}' and cannot accept new messages.",
        )

    try:
        return await orchestrator.process_message(db=db, session=session, request=request)
    except LLMAuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except (LLMResponseError, LLMError, RetrievalError, OrchestrationError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get(
    "/{session_id}/messages",
    response_model=List[SessionMessageItem],
    summary="List chronological messages and turn summaries for a session",
)
def get_session_messages(
    session_id: str,
    db: Session = Depends(get_db),
):
    """Returns all messages belonging to a session in chronological order."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )

    messages = (
        db.query(MessageModel)
        .filter(MessageModel.session_id == session_id)
        .order_by(MessageModel.turn_number.asc(), MessageModel.id.asc())
        .all()
    )

    items: List[SessionMessageItem] = []
    for msg in messages:
        analysis = msg.turn_analysis
        esc = msg.escalation_score
        fb = msg.coaching_feedback
        items.append(
            SessionMessageItem(
                id=msg.id,
                session_id=msg.session_id,
                sender=msg.sender,
                text=msg.text,
                turn_number=msg.turn_number,
                created_at=msg.created_at,
                has_analysis=analysis is not None,
                intent=analysis.intent if analysis else None,
                emotion=analysis.emotion if analysis else None,
                frustration_level=analysis.frustration_level if analysis else None,
                escalation_level=esc.level if esc else None,
                escalation_score=esc.score if esc else None,
                alert_triggered=esc.alert_triggered if esc else None,
                recommendation_count=len(msg.recommendations),
                has_coaching=fb is not None,
            )
        )
    return items


@router.get(
    "/{session_id}/turns/{message_id}",
    response_model=TurnDetailResponse,
    summary="Retrieve persisted analysis, recommendations, coaching, and escalation for a turn",
)
def get_turn_detail(
    session_id: str,
    message_id: int,
    db: Session = Depends(get_db),
):
    """Returns all persisted multi-agent outputs associated with a specific session message."""
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )

    msg = (
        db.query(MessageModel)
        .filter(MessageModel.id == message_id, MessageModel.session_id == session_id)
        .first()
    )
    if not msg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Message ID {message_id} was not found in session '{session_id}'.",
        )

    analysis_data = None
    if msg.turn_analysis is not None:
        ta = msg.turn_analysis
        analysis_data = {
            "intent": ta.intent,
            "emotion": ta.emotion,
            "frustration_level": ta.frustration_level,
            "satisfaction_trend": ta.satisfaction_trend,
            "confidence": ta.confidence,
            "created_at": ta.created_at.isoformat(),
        }

    rec_rows = (
        db.query(Recommendation, KBChunk, KBDocument)
        .join(KBChunk, Recommendation.chunk_id == KBChunk.id)
        .join(KBDocument, KBChunk.document_id == KBDocument.id)
        .filter(Recommendation.message_id == msg.id)
        .order_by(Recommendation.rank.asc())
        .all()
    )
    recommendations_data = [
        {
            "chunk_id": chunk.id,
            "document_id": doc.id,
            "source": doc.filename,
            "section": chunk.section,
            "page_number": chunk.page_number,
            "content": chunk.text,
            "relevance_score": rec.relevance_score,
            "rank": rec.rank,
        }
        for rec, chunk, doc in rec_rows
    ]

    coaching_data = None
    if msg.coaching_feedback is not None:
        fb = msg.coaching_feedback
        coaching_data = {
            "suggested_reply": fb.suggested_reply,
            "tone_score": fb.tone_score,
            "clarity_score": fb.clarity_score,
            "agent_message_id": fb.agent_message_id,
            "tips": [
                {
                    "category": tip.category,
                    "tip_text": tip.tip_text,
                    "position": tip.position,
                }
                for tip in fb.tips
            ],
            "created_at": fb.created_at.isoformat(),
        }

    escalation_data = None
    if msg.escalation_score is not None:
        esc = msg.escalation_score
        escalation_data = {
            "score": esc.score,
            "level": esc.level,
            "reasoning": esc.reasoning,
            "recommended_actions": [line for line in esc.recommended_action.splitlines() if line.strip()],
            "alert_triggered": esc.alert_triggered,
            "created_at": esc.created_at.isoformat(),
        }

    runs = (
        db.query(AgentRun)
        .filter(AgentRun.session_id == session_id, AgentRun.message_id == msg.id)
        .order_by(AgentRun.id.asc())
        .all()
    )
    agent_runs = [
        AgentExecutionInfo(agent_name=r.agent_name, status=r.status, latency_ms=r.latency_ms)
        for r in runs
    ]

    return TurnDetailResponse(
        session_id=session_id,
        message=MessageSummary.model_validate(msg),
        analysis=analysis_data,
        recommendations=recommendations_data,
        coaching=coaching_data,
        escalation=escalation_data,
        agent_runs=agent_runs,
    )
