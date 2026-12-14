
from fastapi import APIRouter, Depends, HTTPException

from sqlalchemy.orm import Session

from app.db.database import get_db

from app.db.models import (
    SupportSession,
    Message,
    CoachingFeedback,
    EscalationRisk,
    SessionReport
)

from app.schemas.conversation import (
    CustomerMessageRequest,
    SimulatorRequest,
    AgentResponseRequest
)

from app.services.orchestrator import (
    process_customer_message,
    process_agent_response,
    get_conversation_history
)

from app.agents.agent_service import (
    simulate_customer_message,
    generate_session_summary
)


# --------------------------------------------------
# ROUTER
# --------------------------------------------------

router = APIRouter(
    prefix="/sessions",
    tags=["AI Conversation Pipeline"]
)


# --------------------------------------------------
# SESSION VALIDATION
# --------------------------------------------------

def get_active_session(
    db: Session,
    session_id: str
) -> SupportSession:

    session = (
        db.query(SupportSession)
        .filter(SupportSession.id == session_id)
        .first()
    )

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    if session.status != "active":
        raise HTTPException(
            status_code=400,
            detail="Session is already completed"
        )

    return session


# --------------------------------------------------
# MANUAL CUSTOMER MESSAGE
# --------------------------------------------------

@router.post("/{session_id}/messages")
def process_message(
    session_id: str,
    request: CustomerMessageRequest,
    db: Session = Depends(get_db)
):

    session = get_active_session(db, session_id)

    try:
        result = process_customer_message(
            db=db,
            session=session,
            customer_message=request.content,
            source="manual"
        )

        return result

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Conversation processing failed: {str(exc)}"
        )


# --------------------------------------------------
# SIMULATOR: GENERATE CUSTOMER MESSAGE
# --------------------------------------------------

@router.post("/{session_id}/simulator/next")
def simulator_next_turn(
    session_id: str,
    request: SimulatorRequest,
    db: Session = Depends(get_db)
):

    session = get_active_session(db, session_id)

    if session.mode != "simulator":
        raise HTTPException(
            status_code=400,
            detail="This session is not in simulator mode"
        )

    history = get_conversation_history(
        db,
        session_id
    )

    try:
        simulated = simulate_customer_message(
            scenario=session.scenario or "General customer support",
            customer_name=session.customer_name,
            difficulty=request.difficulty,
            behavior=request.behavior,
            conversation_history=history
        )

        customer_message = simulated.get(
            "customer_message",
            ""
        )

        if not customer_message:
            raise ValueError(
                "Simulator did not generate a customer message"
            )

        result = process_customer_message(
            db=db,
            session=session,
            customer_message=customer_message,
            source="simulator"
        )

        result["simulation"] = simulated

        return result

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Simulation failed: {str(exc)}"
        )


# --------------------------------------------------
# SAVE AND EVALUATE AGENT RESPONSE
# --------------------------------------------------

@router.post("/{session_id}/agent-reply")
def save_agent_reply(
    session_id: str,
    request: AgentResponseRequest,
    db: Session = Depends(get_db)
):

    session = get_active_session(db, session_id)

    # Preserve the correct source for each session mode.
    source = (
        "simulator"
        if session.mode == "simulator"
        else "manual"
    )

    try:
        result = process_agent_response(
            db=db,
            session=session,
            agent_response=request.content,
            source=source
        )

        # Return the orchestrator response directly.
        # Evaluation scores are available under result["evaluation"].
        return result

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Agent response evaluation failed: {str(exc)}"
        )


# --------------------------------------------------
# CONVERSATION HISTORY
# --------------------------------------------------

@router.get("/{session_id}/messages")
def get_messages(
    session_id: str,
    db: Session = Depends(get_db)
):

    session = (
        db.query(SupportSession)
        .filter(SupportSession.id == session_id)
        .first()
    )

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    messages = (
        db.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.sequence_number)
        .all()
    )

    return [
        {
            "id": message.id,
            "role": message.role,
            "content": message.content,
            "sequence_number": message.sequence_number,
            "source": message.source,
            "created_at": message.created_at
        }
        for message in messages
    ]


# --------------------------------------------------
# POST-INTERACTION SUMMARY
# --------------------------------------------------

@router.post("/{session_id}/summary")
def create_session_summary(
    session_id: str,
    db: Session = Depends(get_db)
):

    session = (
        db.query(SupportSession)
        .filter(SupportSession.id == session_id)
        .first()
    )

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    history = get_conversation_history(
        db,
        session_id
    )

    if not history:
        raise HTTPException(
            status_code=400,
            detail="Cannot generate summary for an empty session"
        )

    # Include only evaluations of actual agent replies.
    coaching_records = (
        db.query(CoachingFeedback)
        .join(
            Message,
            CoachingFeedback.message_id == Message.id
        )
        .filter(
            CoachingFeedback.session_id == session_id,
            Message.role == "agent"
        )
        .all()
    )

    escalation_records = (
        db.query(EscalationRisk)
        .filter(
            EscalationRisk.session_id == session_id
        )
        .all()
    )

    coaching_data = [
        {
            "tone": record.tone,
            "clarity_score": record.clarity_score,
            "empathy_score": record.empathy_score,
            "professionalism_score": record.professionalism_score,
            "scores": record.scores,
            "feedback": record.feedback
        }
        for record in coaching_records
    ]

    escalation_data = [
        {
            "risk_score": record.risk_score,
            "risk_level": record.risk_level,
            "risk_reasons": record.risk_reasons,
            "recommended_action": record.recommended_action
        }
        for record in escalation_records
    ]

    try:
        summary = generate_session_summary(
            conversation_history=history,
            coaching_records=coaching_data,
            escalation_records=escalation_data
        )

        existing_report = (
            db.query(SessionReport)
            .filter(
                SessionReport.session_id == session_id
            )
            .first()
        )

        if existing_report:
            existing_report.summary = summary.get(
                "summary",
                ""
            )

            existing_report.strengths = summary.get(
                "strengths",
                []
            )

            existing_report.improvement_areas = summary.get(
                "improvement_areas",
                []
            )

            existing_report.metrics = summary.get(
                "metrics",
                {}
            )

            db.commit()
            db.refresh(existing_report)

            report = existing_report

        else:
            report = SessionReport(
                session_id=session_id,
                summary=summary.get("summary", ""),
                strengths=summary.get("strengths", []),
                improvement_areas=summary.get(
                    "improvement_areas",
                    []
                ),
                metrics=summary.get("metrics", {})
            )

            db.add(report)
            db.commit()
            db.refresh(report)

        return {
            "session_id": session_id,
            "report_id": report.id,
            "summary": report.summary,
            "strengths": report.strengths,
            "improvement_areas": report.improvement_areas,
            "metrics": report.metrics
        }

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Summary generation failed: {str(exc)}"
        )
