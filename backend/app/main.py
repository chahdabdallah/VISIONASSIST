from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.api.router import router as api_router
from backend.app.core.config import get_settings
from backend.app.core.http_security import ConfiguredCORSMiddleware
from backend.app.core.logging_setup import configure_logging

configure_logging("backend-app.log")


async def _close_abandoned_sessions():
    """Mark long-abandoned phone sessions stopped; never blocks startup."""
    import asyncio
    from backend.app.services.stale_sessions import (
        close_abandoned_sessions_at_startup,
    )
    try:
        await asyncio.wait_for(
            asyncio.to_thread(close_abandoned_sessions_at_startup), timeout=10,
        )
    except Exception:
        pass


@asynccontextmanager
async def session_lifespan(app: FastAPI):
    settings = get_settings()
    await _close_abandoned_sessions()
    coordinator = None
    claim = None
    app.state.worker_coordinator = None

    if settings.worker_command is not None:
        from pathlib import Path
        import os
        from backend.app.services.worker_coordinator import (
            SessionClaim, WorkerCoordinator,
        )
        from backend.app.services.worker_transport import WorkerPipe

        root = Path(__file__).resolve().parents[2]
        lock_directory = (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "VISIONASSIST" / "worker-locks"
        )

        # This deployment supports one coordinator-owning backend process.
        claim = SessionClaim(lock_directory / "controller.lock")
        command = list(settings.worker_command)

        def launch_worker():
            return WorkerPipe(
                command,
                cwd=root,
                timeout=settings.worker_control_timeout_seconds,
            )

        coordinator = WorkerCoordinator(
            launch_worker,
            lock_directory=lock_directory,
            # Pre-load the vision models before the first session.
            keep_spare=os.environ.get("VISION_SPARE_WORKER", "1").strip().lower()
            not in {"0", "false", "no"},
        )
        app.state.worker_coordinator = coordinator

    retry_loop = None
    app.state.cleanup_retry_loop = None
    try:
        if settings.session_cleanup_retry_enabled:
            from sqlalchemy.orm import sessionmaker
            from database.session import get_engine
            from backend.app.services.cleanup_retry import (
                CleanupRetryLoop, SessionCleanupBatch,
            )
            from backend.app.services.livekit_admin import get_room_admin

            room_admin = get_room_admin()
            if coordinator is not None or room_admin is not None:
                factory = sessionmaker(
                    bind=get_engine(), expire_on_commit=False,
                )
                batch = SessionCleanupBatch(
                    factory,
                    coordinator=coordinator,
                    room_admin=room_admin,
                    batch_size=settings.session_cleanup_retry_batch_size,
                )
                retry_loop = CleanupRetryLoop(
                    batch,
                    interval_seconds=settings.session_cleanup_retry_interval_seconds,
                )
                retry_loop.start()
                app.state.cleanup_retry_loop = retry_loop
        yield
    finally:
        import asyncio
        try:
            if retry_loop is not None:
                await asyncio.to_thread(retry_loop.stop)
        finally:
            if coordinator is not None:
                await asyncio.to_thread(coordinator.shutdown)
            if claim is not None:
                claim.close()
            app.state.worker_coordinator = None
            app.state.cleanup_retry_loop = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.app.services.question_maintenance import question_maintenance

    from backend.app.services.worker_renewal import worker_credential_renewal
    from backend.app.ai.question_pipeline import question_pipeline

    async with session_lifespan(app):
        async with worker_credential_renewal(app):
            async with question_maintenance(app):
                async with question_pipeline(app):
                    yield


class HealthResponse(BaseModel):
    status: str


app = FastAPI(
    title="VISIONASSIST API",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(api_router, prefix="/api/v1")
app.add_middleware(ConfiguredCORSMiddleware)


@app.middleware("http")
async def protect_api_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        vary = response.headers.get("Vary", "")
        if "authorization" not in {
            part.strip().lower() for part in vary.split(",")
        }:
            response.headers["Vary"] = ", ".join(
                filter(None, [vary, "Authorization"])
            )
    return response


def error_response(
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": str(uuid4()),
            }
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    if exc.status_code == 404:
        return error_response(
            404, "NOT_FOUND", "The requested resource was not found.", exc.headers
        )
    return error_response(
        exc.status_code, "HTTP_ERROR", "The request could not be completed.", exc.headers
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return error_response(422, "VALIDATION_ERROR", "The request data is invalid.")


from backend.app.services.audio_validation import AudioValidationError


@app.exception_handler(AudioValidationError)
async def audio_validation_error_handler(
    request: Request, exc: AudioValidationError,
) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health() -> HealthResponse:
    """Liveness only: the API process answers. See /health/ready."""
    return HealthResponse(status="ok")


@app.get("/health/ready", tags=["Health"])
def health_ready(request: Request) -> JSONResponse:
    """Every component a voice question needs, checked for real (503 if not)."""
    from backend.app.core.config import get_settings
    from backend.app.core.readiness import readiness_report

    report = readiness_report(request.app, get_settings())
    return JSONResponse(report, status_code=200 if report["status"] == "ready" else 503)
