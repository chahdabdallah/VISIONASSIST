"""Read-only local pairing configuration for the mobile application."""

from fastapi import APIRouter, Response
from pydantic import BaseModel

from backend.app.core.config import get_settings

router = APIRouter(tags=["Pairing"])


class PairingResponse(BaseModel):
    """Non-secret endpoints needed by a phone on the trusted demo network."""

    backend_url: str
    livekit_url: str


@router.get("/pairing", response_model=PairingResponse)
def get_pairing(response: Response) -> PairingResponse:
    """Return the operator-configured LAN or Tailscale endpoints, never tokens."""
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    return PairingResponse(
        backend_url=settings.public_backend_url or "http://localhost:8000",
        livekit_url=settings.public_livekit_url or settings.livekit_url,
    )
