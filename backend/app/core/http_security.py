"""CORS restricted to explicit, configured dashboard origins."""

from starlette.middleware.cors import CORSMiddleware

from backend.app.core.config import get_settings


class ConfiguredCORSMiddleware:
    """Resolve the allowlist once and refresh only when settings change."""

    def __init__(self, app):
        self.app = app
        self._origins = None
        self._middleware = None

    async def __call__(self, scope, receive, send):
        origins = tuple(get_settings().cors_allowed_origins)
        if origins != self._origins:
            self._middleware = CORSMiddleware(
                self.app,
                allow_origins=list(origins),
                allow_credentials=False,
                allow_methods=["GET", "POST", "DELETE"],
                allow_headers=["Authorization", "Content-Type"],
            )
            self._origins = origins
        await self._middleware(scope, receive, send)
