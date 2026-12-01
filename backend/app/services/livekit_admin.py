"""Server-only LiveKit room control. No media inference or public endpoints."""

import asyncio
from dataclasses import dataclass, field
import uuid
from urllib.parse import urlsplit, urlunsplit

from backend.app.core.config import get_settings
from backend.app.models.identity import room_name_for_session
from backend.app.services.session_runtime import StreamStatus


class LiveKitControlError(RuntimeError):
    pass


@dataclass(frozen=True)
class LiveKitRoomAdmin:
    url: str
    api_key: str = field(repr=False)
    api_secret: str = field(repr=False)
    timeout_seconds: float = 5

    def _check_scope(self, session_id, room_name):
        if (
            not isinstance(session_id, uuid.UUID)
            or room_name != room_name_for_session(session_id)
        ):
            raise ValueError("LiveKit room does not match session.")

    def _http_url(self):
        parsed = urlsplit(self.url)
        scheme = {"ws": "http", "wss": "https"}.get(
            parsed.scheme, parsed.scheme
        )
        return urlunsplit(parsed._replace(scheme=scheme))

    async def _call(self, action, room_name):
        # Lazy imports preserve the lightweight API startup boundary.
        from aiohttp import ClientTimeout
        from livekit import api

        client = api.LiveKitAPI(
            url=self._http_url(),
            api_key=self.api_key,
            api_secret=self.api_secret,
            timeout=ClientTimeout(total=self.timeout_seconds),
        )
        try:
            if action == "delete":
                await client.room.delete_room(
                    api.DeleteRoomRequest(room=room_name)
                )
                return None

            response = await client.room.list_participants(
                api.ListParticipantsRequest(room=room_name)
            )
            return response.participants
        except api.TwirpError as exc:
            code = getattr(exc.code, "value", exc.code)
            if code == "not_found":
                return [] if action == "list" else None
            raise LiveKitControlError("LiveKit room operation failed.") from None
        except Exception:
            raise LiveKitControlError("LiveKit room operation unavailable.") from None
        finally:
            await client.aclose()

    def delete_room(self, session_id, room_name):
        """Call from a synchronous endpoint/thread, not a running event loop."""
        self._check_scope(session_id, room_name)
        asyncio.run(self._call("delete", room_name))

    def camera_publication(self, session_id, room_name) -> StreamStatus:
        self._check_scope(session_id, room_name)

        try:
            participants = asyncio.run(self._call("list", room_name))
            from livekit import api

            camera = next(
                (
                    participant for participant in participants
                    if participant.identity == f"camera_{session_id}"
                ),
                None,
            )
            if camera is None:
                return StreamStatus(
                    state="disconnected",
                    camera_publishing=False,
                )

            publishing = any(
                track.type == api.TrackType.VIDEO
                and track.source == api.TrackSource.CAMERA
                and not track.muted
                for track in camera.tracks
            )
            return StreamStatus(
                state="connected",
                camera_publishing=publishing,
            )
        except Exception:
            return StreamStatus(
                state="unavailable",
                camera_publishing=False,
            )


def get_room_admin():
    settings = get_settings()
    key = settings.livekit_api_key
    secret = settings.livekit_api_secret
    if (
        key is None or secret is None
        or not key.get_secret_value().strip()
        or not secret.get_secret_value().strip()
    ):
        return None

    return LiveKitRoomAdmin(
        url=settings.livekit_url,
        api_key=key.get_secret_value(),
        api_secret=secret.get_secret_value(),
    )
