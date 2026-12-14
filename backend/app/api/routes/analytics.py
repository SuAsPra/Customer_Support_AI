
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import (
    SupportSession,
    Message,
    TurnAnalysis,
    Recommendation,
    CoachingFeedback,
    EscalationRisk,
)


router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"]
)

INDIA_TIMEZONE = ZoneInfo("Asia/Kolkata")


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def safe_number(value):
    """Convert a value to float safely."""
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def average(values):
    """Calculate average while ignoring missing values."""
    valid_values = [
        value for value in values
        if value is not None
    ]

    if not valid_values:
        return 0

    return round(sum(valid_values) / len(valid_values), 2)


def normalize_datetime(value):
    """Normalize database datetime values to UTC."""
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def calculate_duration(session):
    """Calculate completed session duration in minutes."""
    start = normalize_datetime(session.started_at)
    end = normalize_datetime(session.ended_at)

    if not start or not end:
        return None

    duration = (end - start).total_seconds()

    return max(0, duration / 60)


# --------------------------------------------------
# ANALYTICS DASHBOARD
# --------------------------------------------------

@router.get("/dashboard")
def get_analytics_dashboard(
    db: Session = Depends(get_db)
):

    # --------------------------------------------------
    # 1. FETCH DATABASE RECORDS
    # --------------------------------------------------

    sessions = db.query(SupportSession).all()
    messages = db.query(Message).all()
    analyses = db.query(TurnAnalysis).all()
    recommendations = db.query(Recommendation).all()
    coaching_records = db.query(CoachingFeedback).all()
    escalation_records = db.query(EscalationRisk).all()

    session_lookup = {
        session.id: session
        for session in sessions
    }

    message_lookup = {
        message.id: message
        for message in messages
    }

    # --------------------------------------------------
    # 2. SESSION STATISTICS
    # --------------------------------------------------

    total_sessions = len(sessions)

    active_sessions = sum(
        1 for session in sessions
        if session.status == "active"
    )

    completed_sessions = sum(
        1 for session in sessions
        if session.status == "completed"
    )

    durations = [
        calculate_duration(session)
        for session in sessions
    ]

    average_duration = average(durations)

    session_modes = Counter(
        session.mode or "unknown"
        for session in sessions
    )

    # --------------------------------------------------
    # 3. CONVERSATION STATISTICS
    # --------------------------------------------------

    total_messages = len(messages)

    customer_messages = sum(
        1 for message in messages
        if message.role == "customer"
    )

    agent_messages = sum(
        1 for message in messages
        if message.role == "agent"
    )

    # --------------------------------------------------
    # 4. INTENT AND SENTIMENT DISTRIBUTION
    # --------------------------------------------------

    intent_distribution = Counter(
        analysis.intent or "unknown"
        for analysis in analyses
    )

    sentiment_distribution = Counter(
        analysis.sentiment or "unknown"
        for analysis in analyses
    )

    # --------------------------------------------------
    # 5. ACTUAL AGENT COACHING PERFORMANCE
    # --------------------------------------------------

    clarity_scores = []
    empathy_scores = []
    professionalism_scores = []
    overall_scores = []

    agent_scores = defaultdict(list)

    agent_evaluation_count = 0

    for record in coaching_records:

        # Only evaluate feedback linked to actual agent replies.
        message = message_lookup.get(record.message_id)

        if message is None or message.role != "agent":
            continue

        agent_evaluation_count += 1

        clarity = safe_number(record.clarity_score)
        empathy = safe_number(record.empathy_score)

        professionalism = safe_number(
            record.professionalism_score
        )

        scores = record.scores or {}

        # Support both existing score key formats.
        overall = safe_number(
            scores.get("overall_score")
        )

        if overall is None:
            overall = safe_number(
                scores.get("overall")
            )

        if overall is None:
            available_scores = [
                score for score in [
                    clarity,
                    empathy,
                    professionalism
                ]
                if score is not None
            ]

            if available_scores:
                overall = sum(available_scores) / len(
                    available_scores
                )

        clarity_scores.append(clarity)
        empathy_scores.append(empathy)
        professionalism_scores.append(professionalism)
        overall_scores.append(overall)

        session = session_lookup.get(record.session_id)

        agent_name = (
            session.agent_name
            if session and session.agent_name
            else "Unassigned"
        )

        if overall is not None:
            agent_scores[agent_name].append(overall)

    agent_performance = [
        {
            "agent_name": agent_name,
            "average_score": average(scores),
            "evaluations": len(scores)
        }
        for agent_name, scores in agent_scores.items()
    ]

    agent_performance.sort(
        key=lambda item: item["average_score"],
        reverse=True
    )

    # --------------------------------------------------
    # 6. ESCALATION STATISTICS
    # --------------------------------------------------

    risk_distribution = Counter(
        (record.risk_level or "unknown").lower()
        for record in escalation_records
    )

    high_risk_count = risk_distribution.get("high", 0)
    medium_risk_count = risk_distribution.get("medium", 0)
    low_risk_count = risk_distribution.get("low", 0)
    critical_risk_count = risk_distribution.get("critical", 0)

    # --------------------------------------------------
    # 7. LAST SEVEN DAYS SESSION TREND
    # --------------------------------------------------

    today = datetime.now(
        INDIA_TIMEZONE
    ).date()

    start_date = today - timedelta(days=6)

    daily_counts = Counter()

    for session in sessions:

        started_at = normalize_datetime(
            session.started_at
        )

        if started_at:

            local_date = started_at.astimezone(
                INDIA_TIMEZONE
            ).date()

            if start_date <= local_date <= today:
                daily_counts[local_date.isoformat()] += 1

    sessions_trend = [
        {
            "date": (
                start_date + timedelta(days=day)
            ).isoformat(),

            "sessions": daily_counts.get(
                (start_date + timedelta(days=day)).isoformat(),
                0
            )
        }
        for day in range(7)
    ]

    # --------------------------------------------------
    # 8. FINAL RESPONSE
    # --------------------------------------------------

    return {

        "summary": {
            "total_sessions": total_sessions,
            "active_sessions": active_sessions,
            "completed_sessions": completed_sessions,
            "average_duration_minutes": average_duration,

            "total_messages": total_messages,
            "customer_messages": customer_messages,
            "agent_messages": agent_messages,

            "total_recommendations": len(recommendations),

            "total_coaching_evaluations": agent_evaluation_count,

            "total_escalation_events": len(escalation_records)
        },

        "session_modes": dict(session_modes),

        "coaching": {
            "average_clarity": average(clarity_scores),
            "average_empathy": average(empathy_scores),
            "average_professionalism": average(
                professionalism_scores
            ),
            "average_overall_score": average(overall_scores)
        },

        "agent_performance": agent_performance,

        "intent_distribution": dict(
            intent_distribution
        ),

        "sentiment_distribution": dict(
            sentiment_distribution
        ),

        "escalation": {
            "total": len(escalation_records),
            "high": high_risk_count,
            "medium": medium_risk_count,
            "low": low_risk_count,
            "critical": critical_risk_count,
            "distribution": dict(risk_distribution)
        },

        "sessions_trend": sessions_trend
    }
