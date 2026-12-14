
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# PROJECT PATHS
PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = PROJECT_ROOT / "backend"
DATA_DIR = BACKEND_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
SAMPLE_DOCS_DIR = DATA_DIR / "sample_docs"
CHROMA_DIR = DATA_DIR / "chroma_db"


class Settings(BaseSettings):

    # Application
    app_name: str = "AI Customer Support Coaching Assistant"
    app_version: str = "1.0.0"
    debug: bool = True

    # API
    api_prefix: str = "/api/v1"

    # Database
    database_url: str = (
        f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"
    )

    # File Storage
    upload_directory: Path = UPLOAD_DIR
    sample_docs_directory: Path = SAMPLE_DOCS_DIR

    # RAG
    chroma_persist_directory: Path = CHROMA_DIR
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 400
    chunk_overlap: int = 50
    retrieval_top_k: int = 5

    # AI PROVIDER CONFIGURATION

    # Priority: Sarvam -> Groq -> Ollama
    llm_provider: str = "sarvam"

    # Sarvam (Primary)
    sarvam_api_key: str | None = Field(
        default=None,
        validation_alias="SARVAM_API_KEY"
    )
    sarvam_model: str = "sarvam-105b-conversations"

    # Groq (Secondary)
    groq_api_key: str | None = Field(
        default=None,
        validation_alias="GROQ_API_KEY"
    )
    groq_model: str = "openai/gpt-oss-120b"

    # Backward compatibility with existing code
    llm_api_key: str | None = Field(
        default=None,
        validation_alias="GROQ_API_KEY"
    )
    llm_model: str = "openai/gpt-oss-120b"

    # Ollama (Final fallback)
    ollama_model: str = "llama3:latest"
    ollama_base_url: str = "http://localhost:11434"

    # Session
    session_timeout_minutes: int = 60

    # File Upload
    max_upload_size_mb: int = 10

    # Environment
    environment: str = "development"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )


settings = Settings()
