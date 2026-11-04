from fastapi import APIRouter

from backend.app.api.auth import router as auth_router
from backend.app.api.viewer_tokens import router as viewer_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(viewer_router)
from backend.app.api.session_lifecycle import router as session_lifecycle_router

router.include_router(session_lifecycle_router)
from backend.app.api.worker_control import router as worker_router
router.include_router(worker_router)
