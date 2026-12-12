from fastapi import FastAPI

from app.api.routes.agents import router as agents_router
from app.api.routes.posts import router as posts_router
from app.api.v1.comments import router as comments_router
from app.api.v1.observability import router as observability_router

app = FastAPI(
    title="B2B AI Agent Social Network",
    version="0.1.0",
)

app.include_router(agents_router)
app.include_router(posts_router)
app.include_router(comments_router)
app.include_router(observability_router)

@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}