"""Owned-session credentials for viewers and legitimate camera reconnects."""

from sqlalchemy import select

from backend.app.models.identity import Session, room_name_for_session


class SessionCredentialNotFound(RuntimeError):
    pass


class SessionCredentialDenied(RuntimeError):
    pass


def issue_owned_participant_credential(
    db, session_id, user_id, *, role, issue,
):
    """Caller must commit/rollback to release the row lock before returning."""
    if role not in {"camera", "dashboard"}:
        raise ValueError("This service does not expose worker credentials.")

    session = db.scalar(
        select(Session)
        .where(
            Session.id == session_id,
            Session.user_id == user_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if session is None:
        raise SessionCredentialNotFound("Session not found.")

    if (
        session.status not in {"created", "active"}
        or session.stop_requested_at is not None
        or session.room_name != room_name_for_session(session.id)
    ):
        raise SessionCredentialDenied("Session does not permit credentials.")

    credential = issue(session.id, role)

    if credential.room_name != session.room_name:
        raise SessionCredentialDenied("Credential room mismatch.")

    if role == "camera":
        valid_identity = (
            credential.participant_identity == f"camera_{session.id}"
        )
    else:
        prefix = f"dashboard_{session.id}_"
        valid_identity = (
            credential.participant_identity.startswith(prefix)
            and len(credential.participant_identity) > len(prefix)
        )

    if not valid_identity:
        raise SessionCredentialDenied("Credential identity mismatch.")

    return credential
