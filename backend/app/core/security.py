"""Password hashing and short-lived bearer tokens."""

import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from dotenv import dotenv_values


password_hasher = PasswordHash.recommended()
TOKEN_ALGORITHM = "HS256"
TOKEN_TTL_MINUTES = 30


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password, password_hash)
    except Exception:
        return False


def get_auth_secret() -> str:
    secret = os.getenv("AUTH_JWT_SECRET") or dotenv_values(".env").get("AUTH_JWT_SECRET")
    if not secret or len(secret) < 32:
        raise RuntimeError(
            "AUTH_JWT_SECRET must be set and contain at least 32 characters."
        )
    return secret


def create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=TOKEN_TTL_MINUTES),
        "purpose": "access",
    }
    return jwt.encode(payload, get_auth_secret(), algorithm=TOKEN_ALGORITHM)


def decode_access_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(
            token,
            get_auth_secret(),
            algorithms=[TOKEN_ALGORITHM],
            options={"require": ["sub", "iat", "exp", "purpose"]},
        )
        if payload["purpose"] != "access":
            raise ValueError("Invalid token purpose")
        return uuid.UUID(payload["sub"])
    except (InvalidTokenError, ValueError, TypeError, KeyError):
        raise ValueError("Invalid or expired access token") from None
