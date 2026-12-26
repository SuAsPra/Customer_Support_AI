import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from app.models.session import (
    CoachingFeedback,
    CoachingTip,
    EscalationScore,
    Message,
    Session as SessionModel,
)


def test_create_coaching_feedback_tips_and_escalation_score(db_session):
    session = SessionModel(
        id="sess-db-day3",
        mode="manual",
        product_context="ShopNest E-Commerce",
        scenario="Delayed refund escalation",
    )
    db_session.add(session)
    db_session.flush()

    msg = Message(
        session_id=session.id,
        sender="customer",
        text="Where is my refund? It has been 12 days!",
        turn_number=1,
    )
    db_session.add(msg)
    db_session.flush()

    feedback = CoachingFeedback(
        message_id=msg.id,
        suggested_reply="I understand how frustrating that delay is. Let me escalate this to billing right away.",
        tone_score=9.0,
        clarity_score=8.5,
    )
    db_session.add(feedback)
    db_session.flush()

    tip1 = CoachingTip(
        feedback_id=feedback.id,
        category="empathy",
        tip_text="Acknowledge the 12-day wait before asking for order details.",
        position=1,
    )
    tip2 = CoachingTip(
        feedback_id=feedback.id,
        category="ownership",
        tip_text="Commit to an explicit next step.",
        position=2,
    )
    esc = EscalationScore(
        message_id=msg.id,
        score=68.0,
        level="high",
        reasoning="Customer waited 12 days for a refund with rising frustration.",
        recommended_action="Escalate to Tier-2 Finance Support and provide ticket reference.",
        alert_triggered=True,
    )
    db_session.add_all([tip1, tip2, esc])
    db_session.commit()

    db_session.refresh(msg)
    assert msg.coaching_feedback is not None
    assert msg.coaching_feedback.tone_score == 9.0
    assert len(msg.coaching_feedback.tips) == 2
    assert msg.coaching_feedback.tips[0].category == "empathy"
    assert msg.escalation_score is not None
    assert msg.escalation_score.score == 68.0
    assert msg.escalation_score.level == "high"
    assert msg.escalation_score.alert_triggered is True


def test_day3_foreign_key_constraints_and_cascade_delete(db_session):
    db_session.execute(text("PRAGMA foreign_keys=ON"))

    session = SessionModel(
        id="sess-db-cascade",
        mode="manual",
        product_context="ApexGear",
        scenario="Defective device",
    )
    db_session.add(session)
    db_session.flush()

    msg = Message(
        session_id=session.id,
        sender="customer",
        text="My headphones stopped working.",
        turn_number=1,
    )
    db_session.add(msg)
    db_session.flush()

    feedback = CoachingFeedback(
        message_id=msg.id,
        suggested_reply="Let's check your warranty eligibility.",
        tone_score=8.0,
        clarity_score=8.0,
    )
    db_session.add(feedback)
    db_session.flush()
    db_session.add(CoachingTip(feedback_id=feedback.id, category="clarity", tip_text="Be concise.", position=1))
    db_session.add(
        EscalationScore(
            message_id=msg.id,
            score=20.0,
            level="low",
            reasoning="Calm first contact.",
            recommended_action="Proceed with warranty troubleshooting.",
            alert_triggered=False,
        )
    )
    db_session.commit()

    # Duplicate CoachingFeedback on same message_id must fail unique constraint
    db_session.add(
        CoachingFeedback(
            message_id=msg.id,
            suggested_reply="Duplicate",
            tone_score=7.0,
            clarity_score=7.0,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Deleting session cascades through message -> coaching_feedback -> coaching_tip & escalation_score
    session_obj = db_session.query(SessionModel).filter(SessionModel.id == "sess-db-cascade").first()
    db_session.delete(session_obj)
    db_session.commit()

    assert db_session.query(CoachingFeedback).count() == 0
    assert db_session.query(CoachingTip).count() == 0
    assert db_session.query(EscalationScore).count() == 0
