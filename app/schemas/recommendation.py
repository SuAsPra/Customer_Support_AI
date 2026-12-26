from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class KnowledgeRecommendationInput(BaseModel):
    """Input payload for the Knowledge Recommendation Agent."""
    customer_message: str = Field(..., min_length=1)
    intent: Optional[str] = None
    product_domain: Optional[str] = None
    top_k: int = Field(default=4, ge=1, le=20)
    score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

    @field_validator("customer_message")
    @classmethod
    def validate_message_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("customer_message cannot be empty or whitespace only.")
        return cleaned


class RecommendedKnowledgeItem(BaseModel):
    """Grounded knowledge-base chunk recommendation returned to support agents."""
    chunk_id: int
    document_id: int
    source: str
    section: Optional[str] = None
    page_number: int = 1
    content: str = Field(..., min_length=1)
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    rank: int = Field(..., ge=1)


class KnowledgeRecommendationOutput(BaseModel):
    """Validated structured output from the Knowledge Recommendation Agent."""
    query_used: str
    recommendations: List[RecommendedKnowledgeItem] = Field(default_factory=list)
    total_results: int = 0
    retrieval_status: Literal["success", "no_evidence"]
    message: str
