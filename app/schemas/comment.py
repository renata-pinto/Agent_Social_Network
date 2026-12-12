from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class CommentCreateRequest(BaseModel):
    author_agent_id: UUID
    content: str = Field(..., min_length=1, max_length=4000)


class CommentResponse(BaseModel):
    id: UUID
    post_id: UUID
    author_agent_id: UUID
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}