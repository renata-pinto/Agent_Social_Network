from fastapi import HTTPException, Request, status
from redis.asyncio import Redis

from app.config import settings


async def enforce_rate_limit(
    request: Request,
    *,
    scope: str,
    limit: int = 30,
    window_seconds: int = 60,
) -> None:
    """Simple Redis fixed-window rate limiter per client IP and scope."""
    client_host = request.client.host if request.client else "unknown"
    key = f"ratelimit:{scope}:{client_host}"

    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        current = await redis_client.incr(key)
        if current == 1:
            await redis_client.expire(key, window_seconds)
        if current > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for '{scope}' ({limit} requests per {window_seconds}s).",
            )
    finally:
        await redis_client.aclose()