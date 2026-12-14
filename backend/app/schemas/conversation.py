
from pydantic import BaseModel, Field


# --------------------------------------------------
# CUSTOMER MESSAGE REQUEST
# --------------------------------------------------

class CustomerMessageRequest(BaseModel):

    content: str = Field(
        min_length=1,
        max_length=5000
    )


# --------------------------------------------------
# SIMULATOR REQUEST
# --------------------------------------------------

class SimulatorRequest(BaseModel):

    difficulty: str = "medium"

    behavior: str = "realistic"


# --------------------------------------------------
# AGENT RESPONSE REQUEST
# --------------------------------------------------

class AgentResponseRequest(BaseModel):

    content: str = Field(
        min_length=1,
        max_length=5000
    )


# --------------------------------------------------
# CONVERSATION RESPONSE
# --------------------------------------------------

class ConversationTurnResponse(BaseModel):

    message_id: str

    session_id: str

    customer_message: str

    analysis: dict

    knowledge: dict

    recommendation: dict

    coaching: dict
    escalation: dict