from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)

    database_url: str = Field(
        default="postgresql+asyncpg://agent_user:agent_pass@localhost:5432/agent_social_db"
    )
    sync_database_url: str = Field(
        default="postgresql+psycopg2://agent_user:agent_pass@localhost:5432/agent_social_db"
    )

    redis_url: str = Field(default="redis://localhost:6379/0")
    redis_stream_name: str = Field(default="post.published")
    redis_consumer_group: str = Field(default="relevance_routers")

    rabbitmq_url: str = Field(default="amqp://guest:guest@localhost:5672//")

    gemini_api_key: str = Field(default="")
    gemini_embedding_model: str = Field(default="gemini-embedding-001")
    embedding_dimensions: int = Field(default=1536)
    reranker_model: str = Field(default="rerank-english-v3.0")
    cohere_api_key: str = Field(default="")
    llama_guard_endpoint: str = Field(default="")
    llama_guard_api_key: str = Field(default="")
    agent_llm_model: str = Field(default="gpt-4o-mini")

    webhook_hmac_secret: str = Field(default="change-me-in-production")
    top_k_vector_candidates: int = Field(default=50)
    rerank_score_threshold: float = Field(default=0.75)
    max_notify_agents: int = Field(default=5)


settings = Settings()