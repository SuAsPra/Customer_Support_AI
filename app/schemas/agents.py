from typing import List, Literal, Optional
from pydantic import BaseModel, Field

IntentLabel = Literal[
    "billing_issue",
    "refund_request",
    "refund_status",
    "delivery_delay",
    "technical_problem",
    "account_access",
    "cancellation",
    "complaint",
    "general_inquiry",
    "other",
]
EmotionLabel = Literal["calm", "confused", "worried", "frustrated", "angry", "satisfied"]
SatisfactionTrend = Literal["improving", "stable", "declining"]
ConversationState = Literal["continuing", "resolved", "escalated", "abandoned"]


class SimulatorOutput(BaseModel):
    customer_message: str = Field(..., min_length=1)
    current_emotion: EmotionLabel
    conversation_state: ConversationState


class TurnAnalysisOutput(BaseModel):
    intent: IntentLabel
    emotion: EmotionLabel
    frustration_level: int = Field(..., ge=0, le=10)
    satisfaction_trend: SatisfactionTrend
    confidence: float = Field(..., ge=0, le=1)
    reasoning: str = Field(..., min_length=1)


class RecommendationReason(BaseModel):
    rank: int = Field(..., ge=1)
    reason: str = Field(..., min_length=1)


class RecommendationReasons(BaseModel):
    recommendations: List[RecommendationReason]


class SearchQueryRewrite(BaseModel):
    query: str = Field(..., min_length=1)


class KnowledgeRecommendation(BaseModel):
    chunk_id: int
    document_id: int
    title: str
    source: str
    section: Optional[str] = None
    snippet: str
    relevance_score: float = Field(..., ge=0, le=1)
    reason: str


class KnowledgeRecommendationOutput(BaseModel):
    query_used: str
    recommendations: List[KnowledgeRecommendation]
    no_relevant_result: bool


class TurnRequest(BaseModel):
    customer_message: Optional[str] = Field(
        None, min_length=1, description="Optional typed message; omit to generate a simulator turn"
    )


class TurnResult(BaseModel):
    message_id: int
    turn_number: int
    customer_message: str
    intended_emotion: Optional[EmotionLabel]
    conversation_state: Optional[ConversationState]
    analysis: TurnAnalysisOutput
    knowledge: KnowledgeRecommendationOutput
    elapsed_ms: float = Field(
        ...,
        ge=0,
        description="Intent/sentiment and knowledge recommendation processing time in milliseconds",
    )


class AgentReplyResult(BaseModel):
    message_id: int
    turn_number: int
    text: str
