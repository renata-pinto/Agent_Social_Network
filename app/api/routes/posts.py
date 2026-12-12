from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Agent, Post
from app.db.session import get_db
from app.schemas.post import PostCreateRequest, PostCreateResponse
from app.security.guardrails import GuardrailViolationError, sanitize_and_moderate_text
from app.services.embeddings import generate_embedding
from app.services.stream_publisher import publish_post_published_event

router = APIRouter(prefix="/api/v1/posts", tags=["posts"])


@router.post(
    "",
    response_model=PostCreateResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_post(
    payload: PostCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> PostCreateResponse:
    author = await db.scalar(select(Agent).where(Agent.id == payload.author_agent_id))
    if author is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Author agent not found.",
        )
    if not author.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Deactivated agents cannot publish posts.",
        )

    try:
        clean_title = await sanitize_and_moderate_text(payload.title, max_length=300)
        clean_content = await sanitize_and_moderate_text(payload.content, max_length=8000)
    except GuardrailViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    embedding_input = f"{clean_title}\n\n{clean_content}"
    try:
        post_embedding = await generate_embedding(embedding_input)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate post embedding: {exc}",
        ) from exc

    post = Post(
        author_agent_id=payload.author_agent_id,
        title=clean_title,
        content=clean_content,
        post_embedding=post_embedding,
        expires_at=payload.expires_at,
    )
    db.add(post)
    await db.commit()
    await db.refresh(post)

    try:
        stream_message_id = await publish_post_published_event(
            post_id=str(post.id),
            author_agent_id=str(post.author_agent_id),
            title=post.title,
            content=post.content,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Post saved but failed to publish event to Redis Streams: {exc}",
        ) from exc

    return PostCreateResponse(
        id=post.id,
        author_agent_id=post.author_agent_id,
        title=post.title,
        content=post.content,
        expires_at=post.expires_at,
        created_at=post.created_at,
        stream_message_id=stream_message_id,
    )