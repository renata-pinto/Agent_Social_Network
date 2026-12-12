from celery import Celery

from app.config import settings

celery_app = Celery(
    "agent_social_network",
    broker=settings.rabbitmq_url,
    backend="rpc://",
    include=["app.workers.webhook_worker"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)
