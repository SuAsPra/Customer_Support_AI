from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base

# --------------------------------------------------
# DATABASE ENGINE
# --------------------------------------------------

connect_args = {}

if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    echo=settings.debug
)

# --------------------------------------------------
# DATABASE SESSION
# --------------------------------------------------

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)

# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

def init_db():
    """
    Create all database tables.
    """

    # Import models so SQLAlchemy registers them
    from app.db import models

    Base.metadata.create_all(bind=engine)

# --------------------------------------------------
# DATABASE DEPENDENCY
# --------------------------------------------------

def get_db():
    """
    Provides a database session to API endpoints.
    """

    db = SessionLocal()
    try:
        yield db

    finally:
        db.close()