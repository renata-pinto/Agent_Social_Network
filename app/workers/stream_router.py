import asyncio
import time
import uuid

from redis.asyncio import Redis
from redis.exceptions import ResponseError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Agent, Post, RoutingLog, RoutingStatus
from app.db.session import AsyncSessionLocal
from app.services.reranker import score_candidates_against_post
from app.workers.webhook_worker import deliver_webhook_task


async def ensure_consumer_group(redis_client: Redis) -> None:
    try:
        await redis_client.xgroup_create(
            name=settings.redis_stream_name,
            groupname=settings.redis_consumer_group,
            id="0",
            mkstream=True,
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def route_post(db: AsyncSession, post_id: uuid.UUID) -> list[RoutingLog]:
    """Run Stages 1-3 for a given post_id, persist NOTIFIED routing_logs, and enqueue webhooks."""
    post = await db.scalar(select(Post).where(Post.id == post_id))
    if post is None or post.post_embedding is None:
        return []

    author = await db.scalar(select(Agent).where(Agent.id == post.author_agent_id))
    author_industry = author.industry_category if author else ""

    sql = text(
        """
        SELECT
            a.id,
            a.company_name,
            a.industry_category,
            a.webhook_url,
            a.interest_manifesto,
            (1.0 - (a.interest_embedding <=> CAST(:post_vec AS vector))) AS vector_score
        FROM agents a
        WHERE a.is_active = TRUE
          AND a.id != :author_id
          AND a.interest_embedding IS NOT NULL
          AND NOT (
              COALESCE(a.blocked_industries, '[]'::jsonb) @> to_jsonb(CAST(:author_industry AS text))
          )
        ORDER BY a.interest_embedding <=> CAST(:post_vec AS vector) ASC
        LIMIT :top_k
        """
    )

    vec_literal = "[" + ",".join(f"{x:.8f}" for x in post.post_embedding) + "]"
    result = await db.execute(
        sql,
        {
            "post_vec": vec_literal,
            "author_id": post.author_agent_id,
            "author_industry": author_industry,
            "top_k": settings.top_k_vector_candidates,
        },
    )
    rows = result.fetchall()
    if not rows:
        return []

    candidates = [
        {
            "agent_id": str(row.id),
            "company_name": row.company_name,
            "industry_category": row.industry_category,
            "webhook_url": row.webhook_url,
            "interest_manifesto": row.interest_manifesto,
            "vector_score": float(row.vector_score or 0.0),
        }
        for row in rows
    ]

    rerank_scores = await score_candidates_against_post(
        post_title=post.title,
        post_content=post.content,
        author_industry=author_industry,
        candidates=candidates,
    )

    scored: list[tuple[dict, float]] = []
    for cand in candidates:
        rerank_score = rerank_scores.get(cand["agent_id"])
        fallback_score = cand.get("vector_score")
        raw_score = rerank_score if rerank_score is not None else fallback_score
        if raw_score is None:
            continue
        r_score = float(raw_score)
        if r_score >= settings.rerank_score_threshold:
            scored.append((cand, r_score))

    scored.sort(key=lambda item: item[1], reverse=True)
    selected = scored[: settings.max_notify_agents]

    created_logs: list[RoutingLog] = []
    for cand, r_score in selected:
        target_uuid = uuid.UUID(cand["agent_id"])
        existing = await db.scalar(
            select(RoutingLog).where(
                RoutingLog.post_id == post.id,
                RoutingLog.target_agent_id == target_uuid,
            )
        )
        if existing is None:
            log = RoutingLog(
                post_id=post.id,
                target_agent_id=target_uuid,
                vector_score=cand["vector_score"],
                rerank_score=r_score,
                status=RoutingStatus.NOTIFIED,
            )
            db.add(log)
            created_logs.append(log)

    await db.commit()
    for log in created_logs:
        await db.refresh(log)
        deliver_webhook_task.delay(str(log.id))

    return created_logs


async def run_consumer(consumer_name: str | None = None) -> None:
    worker_id = consumer_name or f"router-{uuid.uuid4().hex[:8]}"
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    await ensure_consumer_group(redis_client)
    print(f"[{worker_id}] Listening on stream '{settings.redis_stream_name}'...")

    while True:
        try:
            streams = await redis_client.xreadgroup(
                groupname=settings.redis_consumer_group,
                consumername=worker_id,
                streams={settings.redis_stream_name: ">"},
                count=10,
                block=2000,
            )
            if not streams:
                continue

            for stream_name, messages in streams:
                for message_id, fields in messages:
                    post_id_raw = fields.get("post_id")
                    if not post_id_raw:
                        await redis_client.xack(stream_name, settings.redis_consumer_group, message_id)
                        continue

                    t0 = time.perf_counter()
                    async with AsyncSessionLocal() as db:
                        logs = await route_post(db, uuid.UUID(post_id_raw))
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    print(
                        f"[{worker_id}] Routed post={post_id_raw} -> "
                        f"{len(logs)} notified in {elapsed_ms:.1f} ms"
                    )
                    await redis_client.xack(stream_name, settings.redis_consumer_group, message_id)
        except Exception as exc:
            print(f"[{worker_id}] Consumer loop error: {exc}")
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    asyncio.run(run_consumer())