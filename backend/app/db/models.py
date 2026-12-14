import uuid

from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Text,
    Integer,
    Float,
    Boolean,
    ForeignKey,
    DateTime,
    JSON
)

from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# --------------------------------------------------
# UUID GENERATOR
# --------------------------------------------------

def generate_id() -> str:
    return str(uuid.uuid4())

def current_time():
    return datetime.now(timezone.utc)

# --------------------------------------------------
# 1. SUPPORT SESSION
# --------------------------------------------------

class SupportSession(Base):

    __tablename__ = "support_sessions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    mode: Mapped[str] = mapped_column(
        String(20),
        default="manual"
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="active"
    )

    customer_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    scenario: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    agent_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    session_metadata: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan"
    )

    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan"
    )

    coaching_feedback: Mapped[list["CoachingFeedback"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan"
    )

    escalation_events: Mapped[list["EscalationRisk"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan"
    )

    report: Mapped["SessionReport | None"] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False
    )

# --------------------------------------------------
# 2. CONVERSATION MESSAGE
# --------------------------------------------------

class Message(Base):

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("support_sessions.id"),
        index=True
    )

    role: Mapped[str] = mapped_column(
        String(20)
    )

    content: Mapped[str] = mapped_column(
        Text
    )

    sequence_number: Mapped[int] = mapped_column(
        Integer
    )

    source: Mapped[str] = mapped_column(
        String(20),
        default="manual"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    session: Mapped["SupportSession"] = relationship(
        back_populates="messages"
    )

    analysis: Mapped["TurnAnalysis | None"] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
        uselist=False
    )

    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan"
    )

    coaching_feedback: Mapped[list["CoachingFeedback"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan"
    )

    escalation_events: Mapped[list["EscalationRisk"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan"
    )

# --------------------------------------------------
# 3. INTENT AND SENTIMENT ANALYSIS
# --------------------------------------------------

class TurnAnalysis(Base):

    __tablename__ = "turn_analyses"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id"),
        unique=True
    )

    intent: Mapped[str] = mapped_column(
        String(100),
        default="unknown"
    )

    sentiment: Mapped[str] = mapped_column(
        String(50),
        default="neutral"
    )

    confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    entities: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    analysis_summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    message: Mapped["Message"] = relationship(
        back_populates="analysis"
    )

# --------------------------------------------------
# 4. KNOWLEDGE BASE DOCUMENT
# --------------------------------------------------

class KnowledgeDocument(Base):

    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    title: Mapped[str] = mapped_column(
        String(255)
    )

    filename: Mapped[str] = mapped_column(
        String(255)
    )

    file_path: Mapped[str] = mapped_column(
        Text
    )

    source_type: Mapped[str] = mapped_column(
        String(50),
        default="pdf"
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="pending"
    )

    total_chunks: Mapped[int] = mapped_column(
        Integer,
        default=0
    )

    document_metadata: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan"
    )

# --------------------------------------------------
# 5. KNOWLEDGE BASE CHUNKS
# --------------------------------------------------

class KnowledgeChunk(Base):

    __tablename__ = "knowledge_chunks"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    document_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_documents.id"),
        index=True
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer
    )

    content: Mapped[str] = mapped_column(
        Text
    )

    embedding_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    chunk_metadata: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    document: Mapped["KnowledgeDocument"] = relationship(
        back_populates="chunks"
    )

# --------------------------------------------------
# 6. RESPONSE RECOMMENDATIONS
# --------------------------------------------------

class Recommendation(Base):

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("support_sessions.id"),
        index=True
    )

    message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id"),
        nullable=True
    )

    suggested_response: Mapped[str] = mapped_column(
        Text
    )

    knowledge_sources: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    session: Mapped["SupportSession"] = relationship(
        back_populates="recommendations"
    )

    message: Mapped["Message | None"] = relationship(
        back_populates="recommendations"
    )

# --------------------------------------------------
# 7. COACHING FEEDBACK
# --------------------------------------------------

class CoachingFeedback(Base):

    __tablename__ = "coaching_feedback"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("support_sessions.id"),
        index=True
    )

    message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id"),
        nullable=True
    )

    tone: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True
    )

    clarity_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    empathy_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    professionalism_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    scores: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    feedback: Mapped[str] = mapped_column(
        Text,
        default=""
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    session: Mapped["SupportSession"] = relationship(
        back_populates="coaching_feedback"
    )

    message: Mapped["Message | None"] = relationship(
        back_populates="coaching_feedback"
    )

# --------------------------------------------------
# 8. ESCALATION RISK
# --------------------------------------------------

class EscalationRisk(Base):

    __tablename__ = "escalation_risks"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("support_sessions.id"),
        index=True
    )

    message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id"),
        nullable=True
    )

    risk_score: Mapped[float] = mapped_column(
        Float,
        default=0.0
    )

    risk_level: Mapped[str] = mapped_column(
        String(20),
        default="low"
    )

    risk_reasons: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    recommended_action: Mapped[str] = mapped_column(
        Text,
        default=""
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    session: Mapped["SupportSession"] = relationship(
        back_populates="escalation_events"
    )

    message: Mapped["Message | None"] = relationship(
        back_populates="escalation_events"
    )

# --------------------------------------------------
# 9. POST-INTERACTION REPORT
# --------------------------------------------------

class SessionReport(Base):

    __tablename__ = "session_reports"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_id
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("support_sessions.id"),
        unique=True
    )

    summary: Mapped[str] = mapped_column(
        Text,
        default=""
    )

    strengths: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    improvement_areas: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    metrics: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time
    )

    session: Mapped["SupportSession"] = relationship(
        back_populates="report"
    )