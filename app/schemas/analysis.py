from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.simulator import ConversationTurn

IntentLabel = Literal[
    "Order status",
    "Refund request",
    "Cancellation",
    "Product issue",
    "Payment issue",
    "Delivery issue",
    "Account issue",
    "General inquiry",
    "Other",
]

SentimentLabel = Literal["Positive", "Neutral", "Negative"]

EmotionalStateLabel = Literal[
    "Calm",
    "Confused",
    "Frustrated",
    "Angry",
    "Satisfied",
    "Disappointed",
]

SatisfactionTrendLabel = Literal["Improving", "Stable", "Declining"]

_INTENT_CANONICAL: Dict[str, str] = {
    "order status": "Order status",
    "refund request": "Refund request",
    "cancellation": "Cancellation",
    "product issue": "Product issue",
    "payment issue": "Payment issue",
    "delivery issue": "Delivery issue",
    "account issue": "Account issue",
    "general inquiry": "General inquiry",
    "other": "Other",
}

_SENTIMENT_CANONICAL: Dict[str, str] = {
    "positive": "Positive",
    "neutral": "Neutral",
    "negative": "Negative",
}

_EMOTION_CANONICAL: Dict[str, str] = {
    "calm": "Calm",
    "confused": "Confused",
    "frustrated": "Frustrated",
    "angry": "Angry",
    "satisfied": "Satisfied",
    "disappointed": "Disappointed",
}

_TREND_CANONICAL: Dict[str, str] = {
    "improving": "Improving",
    "stable": "Stable",
    "declining": "Declining",
}


def _normalize_label(value: object, lookup: Dict[str, str]) -> object:
    if isinstance(value, str):
        key = value.strip().lower()
        return lookup.get(key, value.strip())
    return value


class IntentClassificationOutput(BaseModel):
    """Structured output for the intent classification prompt."""
    intent: IntentLabel
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    rationale: Optional[str] = None

    @field_validator("intent", mode="before")
    @classmethod
    def normalize_intent(cls, value: object) -> object:
        return _normalize_label(value, _INTENT_CANONICAL)


class SentimentAnalysisOutput(BaseModel):
    """Structured output for the sentiment and emotional progression prompt."""
    sentiment: SentimentLabel
    emotional_state: EmotionalStateLabel
    frustration_level: float = Field(..., ge=0.0, le=10.0)
    satisfaction_trend: SatisfactionTrendLabel
    rationale: Optional[str] = None

    @field_validator("sentiment", mode="before")
    @classmethod
    def normalize_sentiment(cls, value: object) -> object:
        return _normalize_label(value, _SENTIMENT_CANONICAL)

    @field_validator("emotional_state", mode="before")
    @classmethod
    def normalize_emotion(cls, value: object) -> object:
        return _normalize_label(value, _EMOTION_CANONICAL)

    @field_validator("satisfaction_trend", mode="before")
    @classmethod
    def normalize_trend(cls, value: object) -> object:
        return _normalize_label(value, _TREND_CANONICAL)


class IntentSentimentInput(BaseModel):
    """Input payload for Intent & Sentiment Analysis Agent."""
    customer_message: str = Field(..., min_length=1)
    conversation_history: List[ConversationTurn] = Field(default_factory=list)
    product_context: Optional[str] = None
    previous_frustration_level: Optional[float] = Field(default=None, ge=0.0, le=10.0)

    @field_validator("customer_message")
    @classmethod
    def validate_message_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("customer_message cannot be empty or whitespace only.")
        return cleaned


class IntentSentimentOutput(BaseModel):
    """Combined validated structured output for Intent & Sentiment Analysis Agent."""
    intent: IntentLabel
    sentiment: SentimentLabel
    emotional_state: EmotionalStateLabel
    frustration_level: float = Field(..., ge=0.0, le=10.0)
    satisfaction_trend: SatisfactionTrendLabel
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    rationale: Optional[str] = None

    @field_validator("intent", mode="before")
    @classmethod
    def normalize_intent(cls, value: object) -> object:
        return _normalize_label(value, _INTENT_CANONICAL)

    @field_validator("sentiment", mode="before")
    @classmethod
    def normalize_sentiment(cls, value: object) -> object:
        return _normalize_label(value, _SENTIMENT_CANONICAL)

    @field_validator("emotional_state", mode="before")
    @classmethod
    def normalize_emotion(cls, value: object) -> object:
        return _normalize_label(value, _EMOTION_CANONICAL)

    @field_validator("satisfaction_trend", mode="before")
    @classmethod
    def normalize_trend(cls, value: object) -> object:
        return _normalize_label(value, _TREND_CANONICAL)
