
from pydantic import BaseModel, Field, model_validator


class SettingsUpdate(BaseModel):
    # AI configuration
    llm_provider: str | None = Field(
        default=None, min_length=1, max_length=50
    )
    llm_model: str | None = Field(
        default=None, min_length=1, max_length=100
    )

    # RAG configuration
    embedding_model: str | None = Field(
        default=None, min_length=1, max_length=200
    )
    chunk_size: int | None = Field(
        default=None, ge=100, le=2000
    )
    chunk_overlap: int | None = Field(
        default=None, ge=0, le=1000
    )
    retrieval_top_k: int | None = Field(
        default=None, ge=1, le=20
    )

    # Session configuration
    session_timeout_minutes: int | None = Field(
        default=None, ge=1, le=1440
    )

    # Upload configuration
    max_upload_size_mb: int | None = Field(
        default=None, ge=1, le=100
    )

    @model_validator(mode="after")
    def validate_chunk_settings(self):
        if (
            self.chunk_size is not None
            and self.chunk_overlap is not None
            and self.chunk_overlap >= self.chunk_size
        ):
            raise ValueError(
                "Chunk overlap must be smaller than chunk size."
            )

        return self
