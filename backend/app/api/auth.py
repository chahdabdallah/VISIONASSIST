"""Development login and protected session lookup."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from backend.app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from backend.app.models.identity import Session, User
from database.session import get_session


router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 1800


class SessionResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    status: str
    room_name: str


class CurrentSessionResponse(BaseModel):
    """The caller's newest joinable phone session, without LiveKit credentials."""

    session_id: uuid.UUID
    status: str


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: DBSession = Depends(get_session),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()

    try:
        user_id = decode_access_token(credentials.credentials)
    except ValueError:
        raise unauthorized() from None

    user = db.get(User, user_id)
    if user is None:
        raise unauthorized()

    return user


@router.post("/auth/login", response_model=LoginResponse, tags=["Authentication"])
def login(payload: LoginRequest, db: DBSession = Depends(get_session)):
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))

    if user is None or not verify_password(payload.password, user.password_hash):
        raise unauthorized()

    return LoginResponse(access_token=create_access_token(user.id))


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


MINIMUM_PASSWORD_LENGTH = 12


@router.post(
    "/auth/register",
    response_model=LoginResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Authentication"],
)
def register(payload: RegisterRequest, db: DBSession = Depends(get_session)):
    """Create an account (same rules as scripts/create_demo_user.py) and sign in.

    Only creates a user row: the phone creates its own sessions after sign-in,
    exactly as it does for accounts made with the setup script.
    """
    email = payload.email.strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain or " " in email or len(email) > 320:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if len(payload.password) < MINIMUM_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=f"Use a password with at least {MINIMUM_PASSWORD_LENGTH} characters.",
        )
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    user = User(id=uuid.uuid4(), email=email, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Two simultaneous sign-ups with the same email: the unique index wins.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None
    return LoginResponse(access_token=create_access_token(user.id))


@router.get(
    "/sessions/current",
    response_model=CurrentSessionResponse,
    tags=["Sessions"],
)
def get_current_owned_session(
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    """Find the owner's newest created or active phone session for the dashboard."""
    session = db.scalar(
        select(Session)
        .where(
            Session.user_id == user.id,
            Session.status.in_(("created", "active")),
        )
        .order_by(desc(Session.updated_at))
    )
    if session is None:
        raise HTTPException(status_code=404, detail="No active phone session")
    return CurrentSessionResponse(session_id=session.id, status=session.status)


@router.get(
    "/sessions/{session_id}",
    response_model=SessionResponse,
    tags=["Sessions"],
)
def get_owned_session(
    session_id: uuid.UUID,
    user: User = Depends(current_user),
    db: DBSession = Depends(get_session),
):
    session = db.scalar(
        select(Session).where(
            Session.id == session_id,
            Session.user_id == user.id,
        )
    )

    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    return SessionResponse(
        id=session.id,
        user_id=session.user_id,
        status=session.status,
        room_name=session.room_name,
    )
