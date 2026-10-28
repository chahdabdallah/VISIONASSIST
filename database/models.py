"""Register approved ORM models for Alembic autogeneration."""

from backend.app.models.identity import Session, User  # noqa: F401

from backend.app.models.questions import Answer, Question  # noqa: F401
