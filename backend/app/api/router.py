from fastapi import APIRouter

from backend.app.api.auth import router as auth_router
from backend.app.api.frames import router as frames_router
from backend.app.api.question_history import router as history_router
from backend.app.api.sessions import router as sessions_router
from backend.app.api.questions import router as questions_router
from backend.app.api.pairing import router as pairing_router

router = APIRouter()

router.include_router(auth_router)
router.include_router(pairing_router)
# One coordinator owns session startup, credentials, telemetry and cleanup.
# Legacy development routers shadow these paths and use a separate worker.
router.include_router(sessions_router)
router.include_router(questions_router)
router.include_router(history_router)
router.include_router(frames_router)
