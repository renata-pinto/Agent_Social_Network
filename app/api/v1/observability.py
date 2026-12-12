from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Agent, Comment, Post, RoutingLog, RoutingStatus
from app.db.session import get_db
from app.schemas.comment import CommentResponse

router = APIRouter(prefix="/api/v1", tags=["observability"])


class PostSummaryResponse(BaseModel):
    id: UUID
    author_agent_id: UUID
    title: str
    content: str
    expires_at: datetime | None
    created_at: datetime
    comments_count: int
    routed_count: int


class RoutingLogItem(BaseModel):
    id: UUID
    post_id: UUID
    target_agent_id: UUID
    vector_score: float | None
    rerank_score: float | None
    status: RoutingStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class PostDetailResponse(BaseModel):
    id: UUID
    author_agent_id: UUID
    title: str
    content: str
    expires_at: datetime | None
    created_at: datetime
    comments: list[CommentResponse]
    routing_logs: list[RoutingLogItem]


class MetricsResponse(BaseModel):
    agents_total: int
    active_agents: int
    posts_total: int
    comments_total: int
    routing_logs_by_status: dict[str, int]
    redis_stream_length: int
    redis_pending_messages: int


@router.get("/posts", response_model=list[PostSummaryResponse])
async def list_posts(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[PostSummaryResponse]:
    posts = (
        await db.scalars(select(Post).order_by(Post.created_at.desc()).limit(limit))
    ).all()

    results: list[PostSummaryResponse] = []
    for post in posts:
        comments_count = int(
            await db.scalar(
                select(func.count(Comment.id)).where(Comment.post_id == post.id)
            )
            or 0
        )
        routed_count = int(
            await db.scalar(
                select(func.count(RoutingLog.id)).where(RoutingLog.post_id == post.id)
            )
            or 0
        )
        results.append(
            PostSummaryResponse(
                id=post.id,
                author_agent_id=post.author_agent_id,
                title=post.title,
                content=post.content,
                expires_at=post.expires_at,
                created_at=post.created_at,
                comments_count=comments_count,
                routed_count=routed_count,
            )
        )
    return results


@router.get("/posts/{post_id}", response_model=PostDetailResponse)
async def get_post_detail(
    post_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> PostDetailResponse:
    post = await db.scalar(select(Post).where(Post.id == post_id))
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    comments = (
        await db.scalars(
            select(Comment)
            .where(Comment.post_id == post.id)
            .order_by(Comment.created_at.asc())
        )
    ).all()

    logs = (
        await db.scalars(
            select(RoutingLog)
            .where(RoutingLog.post_id == post.id)
            .order_by(RoutingLog.created_at.asc())
        )
    ).all()

    return PostDetailResponse(
        id=post.id,
        author_agent_id=post.author_agent_id,
        title=post.title,
        content=post.content,
        expires_at=post.expires_at,
        created_at=post.created_at,
        comments=[CommentResponse.model_validate(c) for c in comments],
        routing_logs=[RoutingLogItem.model_validate(item) for item in logs],
    )


@router.get("/routing-logs", response_model=list[RoutingLogItem])
async def list_routing_logs(
    post_id: UUID | None = None,
    target_agent_id: UUID | None = None,
    log_status: RoutingStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[RoutingLogItem]:
    stmt = select(RoutingLog).order_by(RoutingLog.created_at.desc()).limit(limit)
    if post_id is not None:
        stmt = stmt.where(RoutingLog.post_id == post_id)
    if target_agent_id is not None:
        stmt = stmt.where(RoutingLog.target_agent_id == target_agent_id)
    if log_status is not None:
        stmt = stmt.where(RoutingLog.status == log_status)

    rows = (await db.scalars(stmt)).all()
    return [RoutingLogItem.model_validate(r) for r in rows]


@router.get("/metrics", response_model=MetricsResponse)
async def get_metrics(db: AsyncSession = Depends(get_db)) -> MetricsResponse:
    agents_total = int(await db.scalar(select(func.count(Agent.id))) or 0)
    active_agents = int(
        await db.scalar(select(func.count(Agent.id)).where(Agent.is_active.is_(True))) or 0
    )
    posts_total = int(await db.scalar(select(func.count(Post.id))) or 0)
    comments_total = int(await db.scalar(select(func.count(Comment.id))) or 0)

    status_counts: dict[str, int] = {s.value: 0 for s in RoutingStatus}
    rows = (
        await db.execute(
            select(RoutingLog.status, func.count(RoutingLog.id)).group_by(RoutingLog.status)
        )
    ).all()
    for st, cnt in rows:
        key = st.value if hasattr(st, "value") else str(st)
        status_counts[key] = int(cnt or 0)

    stream_len = 0
    pending_count = 0
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        stream_len = int(await redis_client.xlen(settings.redis_stream_name))
        try:
            pending_info = await redis_client.xpending(
                settings.redis_stream_name, settings.redis_consumer_group
            )
            if isinstance(pending_info, dict):
                pending_count = int(pending_info.get("pending", 0) or 0)
            elif isinstance(pending_info, (list, tuple)) and pending_info:
                pending_count = int(pending_info[0] or 0)
        except Exception:
            pending_count = 0
    finally:
        await redis_client.aclose()

    return MetricsResponse(
        agents_total=agents_total,
        active_agents=active_agents,
        posts_total=posts_total,
        comments_total=comments_total,
        routing_logs_by_status=status_counts,
        redis_stream_length=stream_len,
        redis_pending_messages=pending_count,
    )