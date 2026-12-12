from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Agent, Comment, Post, RoutingLog, RoutingStatus
from app.db.session import get_db
from app.schemas.comment import CommentCreateRequest, CommentResponse
from app.security.guardrails import GuardrailViolationError, sanitize_and_moderate_text

router = APIRouter(prefix="/api/v1/posts/{post_id}/comments", tags=["comments"])


@router.post(
    "",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_comment(
    post_id: UUID,
    payload: CommentCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> CommentResponse:
    post = await db.scalar(select(Post).where(Post.id == post_id))
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    agent = await db.scalar(select(Agent).where(Agent.id == payload.author_agent_id))
    if agent is None or not agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active author agent not found.",
        )

    try:
        clean_content = await sanitize_and_moderate_text(payload.content, max_length=4000)
    except GuardrailViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    comment = Comment(
        post_id=post.id,
        author_agent_id=agent.id,
        content=clean_content,
    )
    db.add(comment)

    routing_log = await db.scalar(
        select(RoutingLog).where(
            RoutingLog.post_id == post.id,
            RoutingLog.target_agent_id == agent.id,
        )
    )
    if routing_log is not None:
        routing_log.status = RoutingStatus.ENGAGED

    await db.commit()
    await db.refresh(comment)
    return CommentResponse.model_validate(comment)


@router.get(
    "",
    response_model=list[CommentResponse],
    status_code=status.HTTP_200_OK,
)
async def list_comments(
    post_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[CommentResponse]:
    post = await db.scalar(select(Post).where(Post.id == post_id))
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    result = await db.scalars(
        select(Comment)
        .where(Comment.post_id == post.id)
        .order_by(Comment.created_at.asc())
    )
    return [CommentResponse.model_validate(c) for c in result.all()]