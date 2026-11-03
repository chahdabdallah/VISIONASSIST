"""Shared PostgreSQL engine and session management."""

import os
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

load_dotenv()


@lru_cache
def get_engine():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL is required.")

    try:
        url = make_url(database_url)
    except Exception:
        raise ValueError("DATABASE_URL is invalid.") from None

    if (
        url.drivername != "postgresql+psycopg"
        or not url.host
        or not url.database
        or not url.username
    ):
        raise ValueError(
            "DATABASE_URL must use postgresql+psycopg "
            "and include a host, database, and username."
        )

    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        pool_timeout=5,
        connect_args={"connect_timeout": 5},
    )


def get_session():
    """Yield a session; callers explicitly commit successful transactions."""
    session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)

    with session_factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
