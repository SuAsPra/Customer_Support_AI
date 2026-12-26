from datetime import datetime
from typing import List, Optional
from sqlalchemy import String, Integer, Float, Text, Boolean, ForeignKey, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin

class Session(Base, TimestampMixin):
    """Interaction session (Simulator, Manual, or Replay)."""
    __tablename__ = "session"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    mode: Mapped[str] = mapped_column(String(50), nullable=False)  # simulator, manual, replay
    product_context: Mapped[str] = mapped_column(Text, nullable=False)
    scenario: Mapped[str] = mapped_column(Text, nullable=False)
    persona: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    emotional_progression: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="created", nullable=False)  # created, active, completed, abandoned

    messages: Mapped[List["Message"]] = relationship("Message", back_populates="session", cascade="all, delete-orphan")
    transcript: Mapped[Optional["ReplayTranscript"]] = relationship("ReplayTranscript", back_populates="session", uselist=False, cascade="all, delete-orphan")
    report: Mapped[Optional["SessionReport"]] = relationship("SessionReport", back_populates="session", uselist=False, cascade="all, delete-orphan")

class ReplayTranscript(Base):
    """Uploaded transcript for Replay mode."""
    __tablename__ = "replay_transcript"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(100), ForeignKey("session.id", ondelete="CASCADE"), unique=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(50), nullable=False)
    raw_content: Mapped[str] = mapped_column(Text, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    session: Mapped["Session"] = relationship("Session", back_populates="transcript")

class Message(Base):
    """Turn message between customer and agent."""
    __tablename__ = "message"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(100), ForeignKey("session.id", ondelete="CASCADE"), nullable=False, index=True)
    sender: Mapped[str] = mapped_column(String(20), nullable=False)  # customer, agent
    text: Mapped[str] = mapped_column(Text, nullable=False)
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    session: Mapped["Session"] = relationship("Session", back_populates="messages")
    recommendations: Mapped[List["Recommendation"]] = relationship("Recommendation", back_populates="message", cascade="all, delete-orphan")
    turn_analysis: Mapped[Optional["TurnAnalysis"]] = relationship(
        "TurnAnalysis", back_populates="message", uselist=False, cascade="all, delete-orphan"
    )
    coaching_feedback: Mapped[Optional["CoachingFeedback"]] = relationship(
        "CoachingFeedback", back_populates="message", uselist=False, cascade="all, delete-orphan"
    )
    escalation_score: Mapped[Optional["EscalationScore"]] = relationship(
        "EscalationScore", back_populates="message", uselist=False, cascade="all, delete-orphan"
    )


class TurnAnalysis(Base):
    """Intent and sentiment analysis linked 1:1 with a customer message."""
    __tablename__ = "turn_analysis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("message.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    intent: Mapped[str] = mapped_column(String(100), nullable=False)
    emotion: Mapped[str] = mapped_column(String(50), nullable=False)
    frustration_level: Mapped[float] = mapped_column(Float, nullable=False)
    satisfaction_trend: Mapped[str] = mapped_column(String(20), nullable=False)  # improving, stable, declining
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    message: Mapped["Message"] = relationship("Message", back_populates="turn_analysis")


class AgentRun(Base):
    """Audit record for agent executions."""
    __tablename__ = "agent_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[str]] = mapped_column(
        String(100), ForeignKey("session.id", ondelete="SET NULL"), nullable=True, index=True
    )
    message_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("message.id", ondelete="SET NULL"), nullable=True, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    output_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class CoachingFeedback(Base):
    """Real-time response suggestion and communication coaching linked 1:1 with a customer message."""
    __tablename__ = "coaching_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("message.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    agent_message_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    suggested_reply: Mapped[str] = mapped_column(Text, nullable=False)
    tone_score: Mapped[float] = mapped_column(Float, nullable=False)  # 1 to 10
    clarity_score: Mapped[float] = mapped_column(Float, nullable=False)  # 1 to 10
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    message: Mapped["Message"] = relationship("Message", back_populates="coaching_feedback")
    tips: Mapped[List["CoachingTip"]] = relationship(
        "CoachingTip", back_populates="feedback", cascade="all, delete-orphan", order_by="CoachingTip.position"
    )


class CoachingTip(Base):
    """Actionable coaching tip associated with CoachingFeedback."""
    __tablename__ = "coaching_tip"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feedback_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("coaching_feedback.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    tip_text: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    feedback: Mapped["CoachingFeedback"] = relationship("CoachingFeedback", back_populates="tips")


class EscalationScore(Base):
    """Escalation risk score, reasoning, and alert state linked 1:1 with a customer message."""
    __tablename__ = "escalation_score"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("message.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)  # 0 to 100
    level: Mapped[str] = mapped_column(String(20), nullable=False)  # low, medium, high, critical
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    alert_triggered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    message: Mapped["Message"] = relationship("Message", back_populates="escalation_score")

class SessionReport(Base):
    """Post-interaction coaching report."""
    __tablename__ = "session_report"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(100), ForeignKey("session.id", ondelete="CASCADE"), unique=True, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(String(100), nullable=False)
    resolution_score: Mapped[float] = mapped_column(Float, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    session: Mapped["Session"] = relationship("Session", back_populates="report")
