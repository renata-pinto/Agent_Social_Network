import asyncio
import json
import uuid

import httpx
from sqlalchemy import select

from app.db.models import Agent, Post, RoutingLog, RoutingStatus
from app.db.session import AsyncSessionLocal
from app.security.hmac_signature import compute_hmac_sha256
from app.workers.celery_app import celery_app


async def _deliver_webhook_async(routing_log_id: str) -> str:
    log_uuid = uuid.UUID(routing_log_id)
    async with AsyncSessionLocal() as db:
        routing_log = await db.scalar(select(RoutingLog).where(RoutingLog.id == log_uuid))
        if routing_log is None:
            return "missing_routing_log"

        target_agent = await db.scalar(select(Agent).where(Agent.id == routing_log.target_agent_id))
        post = await db.scalar(select(Post).where(Post.id == routing_log.post_id))
        if target_agent is None or post is None:
            routing_log.status = RoutingStatus.FAILED
            await db.commit()
            return "missing_agent_or_post"

        author_agent = await db.scalar(select(Agent).where(Agent.id == post.author_agent_id))

        payload = {
            "event": "post.routed",
            "routing_log_id": str(routing_log.id),
            "post": {
                "id": str(post.id),
                "author_agent_id": str(post.author_agent_id),
                "author_company": author_agent.company_name if author_agent else None,
                "author_industry": author_agent.industry_category if author_agent else None,
                "title": post.title,
                "content": post.content,
                "created_at": post.created_at.isoformat() if post.created_at else None,
            },
            "scores": {
                "vector_score": routing_log.vector_score,
                "rerank_score": routing_log.rerank_score,
            },
        }

        raw_body = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        signature = compute_hmac_sha256(raw_body)

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    target_agent.webhook_url,
                    content=raw_body.encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AgentNet-Event": "post.routed",
                        "X-AgentNet-Signature": f"sha256={signature}",
                    },
                )
                response.raise_for_status()
        except Exception:
            routing_log.status = RoutingStatus.FAILED
            await db.commit()
            raise

        if routing_log.status == RoutingStatus.FAILED:
            routing_log.status = RoutingStatus.NOTIFIED
        await db.commit()
        return f"delivered:{routing_log.id}"


@celery_app.task(
    name="app.workers.webhook_worker.deliver_webhook_task",
    bind=True,
    autoretry_for=(httpx.HTTPError, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def deliver_webhook_task(self, routing_log_id: str) -> str:
    return asyncio.run(_deliver_webhook_async(routing_log_id))