
from fastapi import APIRouter

from app.core.config import settings


router = APIRouter(
    prefix="/settings",
    tags=["Settings"]
)


@router.get("/")
def get_application_settings():
    return {
        "application": {
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "debug": settings.debug
        },

        "ai": {
            "provider": settings.llm_provider,
            "model": settings.llm_model
        },

        "rag": {
            "embedding_model": settings.embedding_model,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "retrieval_top_k": settings.retrieval_top_k
        },

        "storage": {
            "database_type": (
                "SQLite"
                if settings.database_url.startswith("sqlite")
                else "External Database"
            ),
            "vector_database": "ChromaDB"
        },

        "sessions": {
            "timeout_minutes": settings.session_timeout_minutes
        },

        "uploads": {
            "max_upload_size_mb": settings.max_upload_size_mb
        }
    }
