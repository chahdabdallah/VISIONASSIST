from fastapi import APIRouter

from backend.app.api.auth import router as auth_router

router = APIRouter()
router.include_router(auth_router)

from backend.app.api.sessions import router as sessions_router

router.include_router(sessions_router)
