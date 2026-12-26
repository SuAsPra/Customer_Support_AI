from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class ConversationTurn(BaseModel):
    """Single conversational message in prior session history."""
    sender: Literal["customer", "agent"]
    text: str = Field(..., min_length=1)
    turn_number: int = Field(..., ge=1)


class SimulatorInput(BaseModel):
    """Input context for the Customer Simulator Agent aligned with Session fields."""
    product_context: str = Field(..., min_length=1)
    scenario: str = Field(..., min_length=1)
    persona: str = Field(default="impatient", min_length=1)
    emotional_progression: Optional[str] = None
    conversation_history: List[ConversationTurn] = Field(default_factory=list)
    turn_number: int = Field(default=1, ge=1)


class SimulatorOutput(BaseModel):
    """Validated structured JSON output produced by the Customer Simulator Agent."""
    customer_message: str = Field(..., min_length=1)
    current_emotion: str = Field(..., min_length=1)
    turn_number: int = Field(..., ge=1)
    conversation_status: Literal["ongoing", "ended"] = "ongoing"

    @field_validator("customer_message", "current_emotion")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned


class SimulateTurnRequest(BaseModel):
    """Optional payload when triggering the next simulated customer turn."""
    agent_reply: Optional[str] = Field(
        default=None,
        description="Optional support agent reply to record before generating the next customer turn.",
    )


class SimulateTurnResponse(SimulatorOutput):
    """API response returned after generating and persisting a simulated customer turn."""
    session_id: str
    session_status: str
    message_id: int
