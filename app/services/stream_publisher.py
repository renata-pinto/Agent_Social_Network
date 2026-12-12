from redis.asyncio import Redis

from app.config import settings

_redis_client: Redis | None = None


def _get_redis_client() -> Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def publish_post_published_event(
    *,
    post_id: str,
    author_agent_id: str,
    title: str,
    content: str,
) -> str:
    """Append a post.published event to Redis Streams and return the stream entry ID."""
    client = _get_redis_client()
    message_id = await client.xadd(
        settings.redis_stream_name,
        {
            "event_type": "post.published",
            "post_id": post_id,
            "author_agent_id": author_agent_id,
            "title": title,
            "content": content,
        },
    )
    return str(message_id)