import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DBSession

from app.database import get_db
from app.models.session import Message, Session
from app.schemas.agents import AgentReplyResult, TurnRequest, TurnResult
from app.schemas.session import AgentReplyRequest
from app.services.agents.knowledge import KnowledgeRecommendationError
from app.services.agents.llm import (
    LLMConfigurationError,
    LLMOutputError,
    LLMRequestError,
)
from app.services.agents.turn_pipeline import TurnPipeline, TurnPipelineError
from app.services.rag.retriever import RetrievalError

logger = logging.getLogger("support_coach.api.turns")
router = APIRouter(prefix="/sessions", tags=["Milestone 2 Turn Pipeline"])


def get_turn_pipeline() -> TurnPipeline:
    return TurnPipeline()


@router.post(
    "/{session_id}/turns",
    response_model=TurnResult,
    summary="Analyze a customer message and retrieve support knowledge",
)
async def process_turn(
    session_id: str,
    request: TurnRequest,
    db: DBSession = Depends(get_db),
    pipeline: TurnPipeline = Depends(get_turn_pipeline),
):
    session = db.query(Session).filter(Session.id == session_id).first()
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )

    try:
        turn = await pipeline.process_customer_turn(
            db=db,
            session=session,
            customer_message=request.customer_message,
        )
    except TurnPipelineError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except LLMConfigurationError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error))
    except (LLMOutputError, LLMRequestError, KnowledgeRecommendationError, RetrievalError) as error:
        logger.warning("Turn processing failed for session '%s': %s", session_id, error)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error))

    return TurnResult(
        message_id=turn.message.id,
        turn_number=turn.message.turn_number,
        customer_message=turn.message.text,
        intended_emotion=turn.intended_emotion,
        conversation_state=turn.conversation_state,
        analysis=turn.analysis,
        knowledge=turn.knowledge,
        elapsed_ms=turn.elapsed_ms,
    )


@router.post(
    "/{session_id}/messages/{message_id}/reply",
    response_model=AgentReplyResult,
    status_code=status.HTTP_201_CREATED,
    summary="Save a human or scripted support agent reply",
)
def add_agent_reply(
    session_id: str,
    message_id: int,
    request: AgentReplyRequest,
    db: DBSession = Depends(get_db),
):
    session = db.query(Session).filter(Session.id == session_id).first()
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session with ID '{session_id}' not found.",
        )

    customer_message = (
        db.query(Message)
        .filter(
            Message.id == message_id,
            Message.session_id == session_id,
            Message.sender == "customer",
        )
        .first()
    )
    if customer_message is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer message '{message_id}' was not found in session '{session_id}'.",
        )
    if not request.text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Agent reply cannot be empty or whitespace only.",
        )
    existing_reply = (
        db.query(Message)
        .filter(
            Message.session_id == session_id,
            Message.turn_number == customer_message.turn_number,
            Message.sender == "agent",
        )
        .first()
    )
    if existing_reply is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Turn {customer_message.turn_number} already has an agent reply.",
        )

    reply = Message(
        session_id=session_id,
        sender="agent",
        text=request.text.strip(),
        turn_number=customer_message.turn_number,
    )
    db.add(reply)
    db.commit()
    db.refresh(reply)
    return AgentReplyResult(
        message_id=reply.id,
        turn_number=reply.turn_number,
        text=reply.text,
    )
