
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings

from app.api.routes.health import router as health_router
from app.api.routes.sessions import router as session_router
from app.api.routes.knowledge_base import router as knowledge_base_router
from app.api.routes.conversations import router as conversation_router
from app.api.routes.analytics import router as analytics_router
from app.db.database import init_db
from app.api.routes.settings import router as settings_router

# --------------------------------------------------
# APPLICATION LIFECYCLE
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):

    init_db()

    print("Database initialized successfully")
    print(f"{settings.app_name} started")
    print(f"LLM Provider: {settings.llm_provider}")
    print(f"LLM Model: {settings.llm_model}")

    yield

    print(f"{settings.app_name} shutting down")


# --------------------------------------------------
# FASTAPI APPLICATION
# --------------------------------------------------

app = FastAPI(
    title=settings.app_name,
    description=(
        "AI-powered customer support coaching platform "
        "using multi-agent intelligence and RAG."
    ),
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan
)


# --------------------------------------------------
# CORS CONFIGURATION
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# API ROUTERS
# --------------------------------------------------
app.include_router(
    health_router
)

app.include_router(
    session_router,
    prefix=settings.api_prefix
)

app.include_router(
    knowledge_base_router,
    prefix=settings.api_prefix
)

app.include_router(
    conversation_router,
    prefix=settings.api_prefix
)

app.include_router(
    analytics_router,
    prefix=settings.api_prefix
)

app.include_router(
    settings_router,
    prefix=settings.api_prefix
)
# --------------------------------------------------
# ROOT ENDPOINT
# --------------------------------------------------

@app.get("/")
async def root():
    return {
        "application": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "documentation": "/docs",
        "health_check": "/health",
        "api_prefix": settings.api_prefix
    }
