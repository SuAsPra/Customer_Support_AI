from typing import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import get_settings
from app.models.base import Base

settings = get_settings()

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=False
)

# Enable SQLite foreign key constraint enforcement
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    """Initializes tables in database."""
    Base.metadata.create_all(bind=engine)
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        if "message" in tables:
            message_columns = {
                column["name"] for column in inspect(connection).get_columns("message")
            }
            if "intended_emotion" not in message_columns:
                connection.execute(
                    text("ALTER TABLE message ADD COLUMN intended_emotion VARCHAR(50)")
                )
        if "turn_analysis" in tables:
            analysis_columns = {
                column["name"] for column in inspect(connection).get_columns("turn_analysis")
            }
            for name, column_type in (
                ("session_id", "VARCHAR(100)"),
                ("reasoning", "TEXT"),
                ("retrieval_query", "TEXT"),
            ):
                if name not in analysis_columns:
                    connection.execute(
                        text(f"ALTER TABLE turn_analysis ADD COLUMN {name} {column_type}")
                    )
            connection.execute(
                text(
                    "UPDATE turn_analysis "
                    "SET session_id = COALESCE(session_id, "
                    "(SELECT session_id FROM message WHERE message.id = turn_analysis.message_id)), "
                    "reasoning = COALESCE(reasoning, ''), "
                    "retrieval_query = COALESCE(retrieval_query, '') "
                    "WHERE session_id IS NULL OR reasoning IS NULL OR retrieval_query IS NULL"
                )
            )

def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency for database session management."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
