from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# --------------------------------------------------
# SESSION CONFIGURATION
# --------------------------------------------------

SessionMode = Literal["simulator", "manual", "replay"]

SessionStatus = Literal["active", "completed"]


# --------------------------------------------------
# CREATE SESSION
# --------------------------------------------------

class SessionCreate(BaseModel):

    mode: SessionMode = "manual"

    customer_name: str | None = Field(
        default=None,
        max_length=100
    )

    scenario: str | None = Field(
        default=None,
        max_length=2000
    )

    agent_name: str | None = Field(
        default=None,
        max_length=100
    )

    session_metadata: dict = Field(
        default_factory=dict
    )


# --------------------------------------------------
# UPDATE SESSION
# --------------------------------------------------

class SessionUpdate(BaseModel):

    customer_name: str | None = Field(
        default=None,
        max_length=100
    )

    scenario: str | None = Field(
        default=None,
        max_length=2000
    )

    agent_name: str | None = Field(
        default=None,
        max_length=100
    )

    session_metadata: dict | None = None


# --------------------------------------------------
# SESSION RESPONSE
# --------------------------------------------------

class SessionResponse(BaseModel):

    id: str

    mode: SessionMode

    status: SessionStatus

    customer_name: str | None

    scenario: str | None

    agent_name: str | None

    started_at: datetime

    ended_at: datetime | None

    session_metadata: dict

    model_config = ConfigDict(
        from_attributes=True
    )