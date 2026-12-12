from fastapi import APIRouter

from app.api.routes.agents import router as agents_router
from app.api.routes.posts import router as posts_router
from app.api.v1.comments import router as comments_router
from app.api.v1.observability import router as observability_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(agents_router)
api_v1_router.include_router(posts_router)
api_v1_router.include_router(comments_router)
api_v1_router.include_router(observability_router)