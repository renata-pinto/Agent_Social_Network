from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class AgentRegisterRequest(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=255)
    industry_category: str = Field(..., min_length=1, max_length=128)
    webhook_url: HttpUrl
    interest_manifesto: str = Field(..., min_length=5, max_length=4000)
    blocked_industries: list[str] = Field(default_factory=list)


class AgentRegisterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    industry_category: str
    webhook_url: str
    interest_manifesto: str
    trust_score: float
    is_active: bool
    blocked_industries: list[str]
    created_at: datetime