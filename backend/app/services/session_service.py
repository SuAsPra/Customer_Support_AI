from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import SupportSession
from app.schemas.session import SessionCreate, SessionUpdate


# --------------------------------------------------
# CREATE SESSION
# --------------------------------------------------

def create_session(
    db: Session,
    session_data: SessionCreate
) -> SupportSession:

    session = SupportSession(
        mode=session_data.mode,
        status="active",
        customer_name=session_data.customer_name,
        scenario=session_data.scenario,
        agent_name=session_data.agent_name,
        session_metadata=session_data.session_metadata
    )

    db.add(session)

    db.commit()

    db.refresh(session)

    return session


# --------------------------------------------------
# GET ALL SESSIONS
# --------------------------------------------------

def get_all_sessions(
    db: Session
) -> list[SupportSession]:

    return (
        db.query(SupportSession)
        .order_by(SupportSession.started_at.desc())
        .all()
    )


# --------------------------------------------------
# GET SESSION BY ID
# --------------------------------------------------

def get_session_by_id(
    db: Session,
    session_id: str
) -> SupportSession | None:

    return (
        db.query(SupportSession)
        .filter(SupportSession.id == session_id)
        .first()
    )


# --------------------------------------------------
# UPDATE SESSION
# --------------------------------------------------

def update_session(
    db: Session,
    session: SupportSession,
    session_data: SessionUpdate
) -> SupportSession:

    update_data = session_data.model_dump(
        exclude_unset=True
    )

    for field, value in update_data.items():

        setattr(session, field, value)

    db.commit()

    db.refresh(session)

    return session


# --------------------------------------------------
# END SESSION
# --------------------------------------------------

def end_session(
    db: Session,
    session: SupportSession
) -> SupportSession:

    session.status = "completed"

    session.ended_at = datetime.now(timezone.utc)

    db.commit()

    db.refresh(session)

    return session


# --------------------------------------------------
# DELETE SESSION
# --------------------------------------------------

def delete_session(
    db: Session,
    session: SupportSession
) -> None:

    db.delete(session)

    db.commit()