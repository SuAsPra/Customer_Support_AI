from sqlalchemy.orm import Session

from app.db.models import (
    SupportSession,
    Message,
    TurnAnalysis,
    Recommendation,
    CoachingFeedback,
    EscalationRisk
)

from app.agents.agent_service import (
    analyze_customer_message,
    knowledge_recommendation,
    coaching_and_response,
    monitor_escalation_risk,
    evaluate_agent_response
)


# --------------------------------------------------
# CONVERSATION HISTORY
# --------------------------------------------------

def get_conversation_history(
    db: Session,
    session_id: str
) -> list[dict]:

    messages = (
        db.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.sequence_number)
        .all()
    )

    return [
        {
            "role": message.role,
            "content": message.content
        }
        for message in messages
    ]


# --------------------------------------------------
# PROCESS CUSTOMER MESSAGE
# --------------------------------------------------

def process_customer_message(
    db: Session,
    session: SupportSession,
    customer_message: str,
    source: str = "manual"
) -> dict:

    # 1. SAVE CUSTOMER MESSAGE

    last_message = (
        db.query(Message)
        .filter(Message.session_id == session.id)
        .order_by(Message.sequence_number.desc())
        .first()
    )

    sequence_number = (
        last_message.sequence_number + 1
        if last_message
        else 1
    )

    message = Message(
        session_id=session.id,
        role="customer",
        content=customer_message,
        sequence_number=sequence_number,
        source=source
    )

    db.add(message)
    db.flush()

    # 2. GET CONVERSATION HISTORY

    # This history includes the newly saved customer message.
    conversation_history = get_conversation_history(
        db,
        session.id
    )

    # Remove the latest message to get only previous messages.
    previous_history = conversation_history[:-1]

    # 3. INTENT AND SENTIMENT ANALYSIS

    # The Intent & Sentiment Agent receives the previous
    # conversation so it can understand the current message
    # using the conversation context.

    # 3. INTENT AND SENTIMENT ANALYSIS

    session_metadata = session.session_metadata or {}

    analysis = analyze_customer_message(
    customer_message=customer_message,
    conversation_history=previous_history,
    session_metadata=session_metadata
)

    turn_analysis = TurnAnalysis(
        message_id=message.id,
        intent=analysis.get("intent", "unknown"),
        sentiment=analysis.get("sentiment", "neutral"),
        confidence=analysis.get("confidence", 0.0),
        entities=analysis.get("entities", {}),
        analysis_summary=analysis.get("analysis_summary", "")
    )

    db.add(turn_analysis)

    # 4. KNOWLEDGE RETRIEVAL

    knowledge = knowledge_recommendation(
        customer_message=customer_message,
        intent=analysis.get("intent", "unknown")
    )

    # 5. COACHING AND PERSONALIZED RESPONSE

    # Use full conversation history, including the latest
    # customer message, for response generation.

    coaching = coaching_and_response(
        customer_message=customer_message,
        analysis=analysis,
        knowledge=knowledge,
        conversation_history=conversation_history,
        customer_name=session.customer_name
    )

    # 6. ESCALATION RISK

    escalation = monitor_escalation_risk(
        customer_message=customer_message,
        analysis=analysis,
        conversation_history=conversation_history
    )

    # 7. SAVE RECOMMENDATION

    knowledge_sources = [
        {
            "document_title": chunk.get(
                "metadata", {}
            ).get("document_title", "Unknown"),
            "chunk_id": chunk.get("chunk_id"),
            "similarity": chunk.get("similarity")
        }
        for chunk in knowledge.get("retrieved_chunks", [])
    ]

    recommendation = Recommendation(
        session_id=session.id,
        message_id=message.id,
        suggested_response=coaching.get(
            "suggested_response", ""
        ),
        knowledge_sources=knowledge_sources,
        confidence=coaching.get(
            "confidence",
            knowledge.get("confidence", 0.0)
        )
    )

    db.add(recommendation)

    # 8. SAVE COACHING FEEDBACK

    scores = coaching.get("scores", {})

    coaching_feedback = CoachingFeedback(
        session_id=session.id,
        message_id=message.id,
        tone=coaching.get("tone", "professional"),
        clarity_score=coaching.get(
            "clarity_score",
            scores.get("clarity", 0)
        ),
        empathy_score=coaching.get(
            "empathy_score",
            scores.get("empathy", 0)
        ),
        professionalism_score=coaching.get(
            "professionalism_score",
            scores.get("professionalism", 0)
        ),
        scores=scores,
        feedback=coaching.get("feedback", "")
    )

    db.add(coaching_feedback)

    # 9. SAVE ESCALATION RISK

    escalation_event = EscalationRisk(
        session_id=session.id,
        message_id=message.id,
        risk_score=escalation.get("risk_score", 0),
        risk_level=escalation.get("risk_level", "low"),
        risk_reasons=escalation.get("risk_reasons", []),
        recommended_action=escalation.get(
            "recommended_action", ""
        )
    )

    db.add(escalation_event)

    # 10. COMMIT

    db.commit()

    db.refresh(message)
    db.refresh(turn_analysis)
    db.refresh(recommendation)
    db.refresh(coaching_feedback)
    db.refresh(escalation_event)

    # 11. RETURN RESULT

    return {
        "message_id": message.id,
        "session_id": session.id,
        "customer_message": customer_message,
        "analysis": analysis,
        "knowledge": knowledge,
        "recommendation": {
            "id": recommendation.id,
            "suggested_response": recommendation.suggested_response,
            "knowledge_sources": knowledge_sources,
            "confidence": recommendation.confidence
        },
        "coaching": {
            "tone": coaching_feedback.tone,
            "clarity_score": coaching_feedback.clarity_score,
            "empathy_score": coaching_feedback.empathy_score,
            "professionalism_score": coaching_feedback.professionalism_score,
            "scores": coaching_feedback.scores,
            "feedback": coaching_feedback.feedback,
            "strengths": coaching.get("strengths", []),
            "improvement_areas": coaching.get(
                "improvement_areas", []
            )
        },
        "escalation": {
            "risk_score": escalation_event.risk_score,
            "risk_level": escalation_event.risk_level,
            "risk_reasons": escalation_event.risk_reasons,
            "recommended_action": escalation_event.recommended_action
        }
    }


# --------------------------------------------------
# PROCESS ACTUAL AGENT RESPONSE
# --------------------------------------------------

def process_agent_response(
    db: Session,
    session: SupportSession,
    agent_response: str,
    source: str = "simulator"
) -> dict:

    # 1. FIND LATEST CUSTOMER MESSAGE

    latest_customer_message = (
        db.query(Message)
        .filter(
            Message.session_id == session.id,
            Message.role == "customer"
        )
        .order_by(Message.sequence_number.desc())
        .first()
    )

    if not latest_customer_message:
        raise ValueError(
            "No customer message exists for this session."
        )

    customer_message = latest_customer_message.content

    # 2. SAVE ACTUAL AGENT RESPONSE

    last_message = (
        db.query(Message)
        .filter(Message.session_id == session.id)
        .order_by(Message.sequence_number.desc())
        .first()
    )

    sequence_number = (
        last_message.sequence_number + 1
        if last_message
        else 1
    )

    agent_message = Message(
        session_id=session.id,
        role="agent",
        content=agent_response,
        sequence_number=sequence_number,
        source=source
    )

    db.add(agent_message)
    db.flush()

    # 3. GET CONVERSATION HISTORY

    conversation_history = get_conversation_history(
        db,
        session.id
    )

    # 4. GET EXISTING KNOWLEDGE SOURCES

    latest_recommendation = (
        db.query(Recommendation)
        .filter(
            Recommendation.message_id == latest_customer_message.id
        )
        .order_by(Recommendation.created_at.desc())
        .first()
    )

    knowledge = (
        latest_recommendation.knowledge_sources
        if latest_recommendation
        else {}
    )

    # 5. EVALUATE ACTUAL AGENT RESPONSE

    evaluation = evaluate_agent_response(
        customer_message=customer_message,
        agent_response=agent_response,
        conversation_history=conversation_history,
        knowledge=knowledge
    )

    # 6. EXTRACT AND VALIDATE SCORES

    clarity_score = float(
        evaluation.get("clarity_score", 0)
    )

    empathy_score = float(
        evaluation.get("empathy_score", 0)
    )

    professionalism_score = float(
        evaluation.get("professionalism_score", 0)
    )

    accuracy_score = float(
        evaluation.get("accuracy_score", 0)
    )

    relevance_score = float(
        evaluation.get("relevance_score", 0)
    )

    overall_score = float(
        evaluation.get("overall_score", 0)
    )

    scores = {
        "clarity": max(0, min(100, clarity_score)),
        "empathy": max(0, min(100, empathy_score)),
        "professionalism": max(
            0, min(100, professionalism_score)
        ),
        "accuracy": max(0, min(100, accuracy_score)),
        "relevance": max(0, min(100, relevance_score)),
        "overall": max(0, min(100, overall_score))
    }

    # 7. SAVE AGENT COACHING FEEDBACK

    coaching_feedback = CoachingFeedback(
        session_id=session.id,
        message_id=agent_message.id,
        tone="agent_response",
        clarity_score=scores["clarity"],
        empathy_score=scores["empathy"],
        professionalism_score=scores["professionalism"],
        scores=scores,
        feedback=evaluation.get("feedback", "")
    )

    db.add(coaching_feedback)

    # 8. COMMIT

    db.commit()

    db.refresh(agent_message)
    db.refresh(coaching_feedback)

    # 9. RETURN AGENT RESPONSE AND EVALUATION

    return {
        "message_id": agent_message.id,
        "session_id": session.id,
        "agent_response": agent_message.content,
        "evaluation": {
            "clarity_score": coaching_feedback.clarity_score,
            "empathy_score": coaching_feedback.empathy_score,
            "professionalism_score": coaching_feedback.professionalism_score,
            "accuracy_score": scores["accuracy"],
            "relevance_score": scores["relevance"],
            "overall_score": scores["overall"],
            "strengths": evaluation.get("strengths", []),
            "improvement_areas": evaluation.get(
                "improvement_areas", []
            ),
            "feedback": coaching_feedback.feedback
        }
    }