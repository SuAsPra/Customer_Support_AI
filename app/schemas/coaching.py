from typing import List, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.recommendation import KnowledgeRecommendationOutput
from app.schemas.simulator import ConversationTurn


class CoachingTipItem(BaseModel):
    """Actionable micro-coaching tip categorized by communication skill."""
    category: str = Field(..., min_length=1)
    tip_text: str = Field(..., min_length=1)

    @field_validator("category", "tip_text")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned


class CoachingInput(BaseModel):
    """Input context for the Coaching & Response Suggestion Agent."""
    customer_message: str = Field(..., min_length=1)
    conversation_history: List[ConversationTurn] = Field(default_factory=list)
    product_context: Optional[str] = None
    intent_sentiment: IntentSentimentOutput
    knowledge_recommendations: KnowledgeRecommendationOutput
    draft_agent_reply: Optional[str] = None

    @field_validator("customer_message")
    @classmethod
    def validate_customer_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("customer_message cannot be empty or whitespace only.")
        return cleaned


class CoachingOutput(BaseModel):
    """Validated structured output produced by the Coaching & Response Suggestion Agent."""
    suggested_reply: str = Field(..., min_length=1)
    alternative_replies: List[str] = Field(default_factory=list)
    empathy_score: float = Field(..., ge=1.0, le=10.0)
    clarity_score: float = Field(..., ge=1.0, le=10.0)
    tone_score: float = Field(..., ge=1.0, le=10.0)
    accuracy_score: float = Field(..., ge=1.0, le=10.0)
    ownership_score: float = Field(..., ge=1.0, le=10.0)
    coaching_feedback: str = Field(..., min_length=1)
    coaching_tips: List[CoachingTipItem] = Field(default_factory=list)
    insufficient_knowledge: bool = False
    knowledge_gap_note: Optional[str] = None

    @field_validator("suggested_reply", "coaching_feedback")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned
