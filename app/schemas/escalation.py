from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.simulator import ConversationTurn

RiskLevel = Literal["low", "medium", "high", "critical"]

# Proposed 0-100 risk boundaries aligned with schema.sql levels ('low', 'medium', 'high', 'critical')
# because docs/design_document.md did not specify 0-100 numeric thresholds.
ESCALATION_ALERT_THRESHOLD: float = 50.0


def derive_risk_level(score: float) -> RiskLevel:
    """Maps a 0-100 escalation risk score to canonical schema.sql risk levels."""
    if score >= 75.0:
        return "critical"
    if score >= 50.0:
        return "high"
    if score >= 25.0:
        return "medium"
    return "low"


class EscalationInput(BaseModel):
    """Input context for the Escalation Risk Monitor Agent."""
    customer_message: str = Field(..., min_length=1)
    conversation_history: List[ConversationTurn] = Field(default_factory=list)
    product_context: Optional[str] = None
    intent_sentiment: IntentSentimentOutput
    previous_risk_scores: List[float] = Field(default_factory=list)

    @field_validator("customer_message")
    @classmethod
    def validate_customer_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("customer_message cannot be empty or whitespace only.")
        return cleaned


class EscalationOutput(BaseModel):
    """Validated structured output from the Escalation Risk Monitor Agent."""
    risk_score: float = Field(..., ge=0.0, le=100.0)
    risk_level: RiskLevel
    signals: List[str] = Field(default_factory=list)
    reasoning: str = Field(..., min_length=1)
    recommended_actions: List[str] = Field(..., min_length=1)
    alert_triggered: bool = False

    @field_validator("risk_level", mode="before")
    @classmethod
    def normalize_risk_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("reasoning")
    @classmethod
    def validate_reasoning(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reasoning cannot be empty or whitespace only.")
        return cleaned
