from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.coaching import CoachingOutput
from app.schemas.escalation import EscalationOutput
from app.schemas.recommendation import KnowledgeRecommendationOutput


class MessageCreateRequest(BaseModel):
    """Payload for submitting a customer or agent message into a session."""
    sender: Literal["customer", "agent"] = "customer"
    text: str = Field(..., min_length=1, description="Message text content")
    draft_agent_reply: Optional[str] = Field(
        default=None,
        description="Optional draft support agent reply to evaluate during customer-turn coaching.",
    )
    product_domain: Optional[str] = Field(
        default=None,
        description="Optional knowledge-base product_domain filter for RAG retrieval.",
    )
    top_k: int = Field(default=4, ge=1, le=20)
    score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

    @field_validator("text")
    @classmethod
    def validate_text_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty or whitespace only.")
        return cleaned


class MessageSummary(BaseModel):
    """Serialized persisted message."""
    id: int
    session_id: str
    sender: str
    text: str
    turn_number: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AgentExecutionInfo(BaseModel):
    """Execution telemetry for a single agent run in a turn."""
    agent_name: str
    status: str
    latency_ms: int


class TurnPipelineResult(BaseModel):
    """Aggregated response returned after processing a session message turn."""
    session_id: str
    session_status: str
    message: MessageSummary
    intent_sentiment: Optional[IntentSentimentOutput] = None
    knowledge_recommendations: Optional[KnowledgeRecommendationOutput] = None
    coaching: Optional[CoachingOutput] = None
    escalation: Optional[EscalationOutput] = None
    agent_executions: List[AgentExecutionInfo] = Field(default_factory=list)
    total_execution_time_ms: int = 0


class SessionMessageItem(BaseModel):
    """Chronological session message with persisted turn summary indicators."""
    id: int
    session_id: str
    sender: str
    text: str
    turn_number: int
    created_at: datetime
    has_analysis: bool = False
    intent: Optional[str] = None
    emotion: Optional[str] = None
    frustration_level: Optional[float] = None
    escalation_level: Optional[str] = None
    escalation_score: Optional[float] = None
    alert_triggered: Optional[bool] = None
    recommendation_count: int = 0
    has_coaching: bool = False


class TurnDetailResponse(BaseModel):
    """Detailed persisted artifacts for a single customer message turn."""
    session_id: str
    message: MessageSummary
    analysis: Optional[Dict[str, Any]] = None
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    coaching: Optional[Dict[str, Any]] = None
    escalation: Optional[Dict[str, Any]] = None
    agent_runs: List[AgentExecutionInfo] = Field(default_factory=list)
