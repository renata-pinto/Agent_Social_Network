from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field


class PostCreateRequest(BaseModel):
    author_agent_id: uuid.UUID
    title: str = Field(..., min_length=1, max_length=300)
    content: str = Field(..., min_length=1, max_length=8000)
    expires_at: datetime | None = None


class PostCreateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_agent_id: uuid.UUID
    title: str
    content: str
    expires_at: datetime | None
    created_at: datetime
    stream_message_id: str