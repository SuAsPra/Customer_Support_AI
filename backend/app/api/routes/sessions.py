from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db

from app.schemas.session import (
    SessionCreate,
    SessionUpdate,
    SessionResponse
)

from app.services.session_service import (
    create_session,
    get_all_sessions,
    get_session_by_id,
    update_session,
    end_session,
    delete_session
)


# --------------------------------------------------
# ROUTER
# --------------------------------------------------

router = APIRouter(
    prefix="/sessions",
    tags=["Session Management"]
)


# --------------------------------------------------
# CREATE SESSION
# --------------------------------------------------

@router.post(
    "",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED
)
def create_new_session(
    session_data: SessionCreate,
    db: Session = Depends(get_db)
):

    return create_session(db, session_data)


# --------------------------------------------------
# GET ALL SESSIONS
# --------------------------------------------------

@router.get(
    "",
    response_model=list[SessionResponse]
)
def list_sessions(
    db: Session = Depends(get_db)
):

    return get_all_sessions(db)


# --------------------------------------------------
# GET SESSION BY ID
# --------------------------------------------------

@router.get(
    "/{session_id}",
    response_model=SessionResponse
)
def get_session(
    session_id: str,
    db: Session = Depends(get_db)
):

    session = get_session_by_id(
        db,
        session_id
    )

    if session is None:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found"
        )

    return session


# --------------------------------------------------
# UPDATE SESSION
# --------------------------------------------------

@router.patch(
    "/{session_id}",
    response_model=SessionResponse
)
def update_existing_session(
    session_id: str,
    session_data: SessionUpdate,
    db: Session = Depends(get_db)
):

    session = get_session_by_id(
        db,
        session_id
    )

    if session is None:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found"
        )

    if session.status != "active":

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Completed sessions cannot be updated"
        )

    return update_session(
        db,
        session,
        session_data
    )


# --------------------------------------------------
# END SESSION
# --------------------------------------------------

@router.post(
    "/{session_id}/end",
    response_model=SessionResponse
)
def finish_session(
    session_id: str,
    db: Session = Depends(get_db)
):

    session = get_session_by_id(
        db,
        session_id
    )

    if session is None:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found"
        )

    if session.status == "completed":

        return session

    return end_session(
        db,
        session
    )


# --------------------------------------------------
# DELETE SESSION
# --------------------------------------------------

@router.delete(
    "/{session_id}"
)
def remove_session(
    session_id: str,
    db: Session = Depends(get_db)
):

    session = get_session_by_id(
        db,
        session_id
    )

    if session is None:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found"
        )

    delete_session(
        db,
        session
    )

    return {
        "message": "Session deleted successfully",
        "session_id": session_id
    }