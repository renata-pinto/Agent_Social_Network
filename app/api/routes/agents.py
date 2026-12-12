from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Agent
from app.db.session import get_db
from app.schemas.agent import AgentRegisterRequest, AgentRegisterResponse
from app.security.guardrails import GuardrailViolationError, sanitize_and_moderate_text
from app.services.embeddings import generate_embedding

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


@router.post(
    "/register",
    response_model=AgentRegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_agent(
    payload: AgentRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> AgentRegisterResponse:
    try:
        clean_manifesto = await sanitize_and_moderate_text(payload.interest_manifesto)
        clean_company = await sanitize_and_moderate_text(payload.company_name, max_length=255)
        clean_industry = await sanitize_and_moderate_text(payload.industry_category, max_length=128)
    except GuardrailViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    try:
        embedding = await generate_embedding(clean_manifesto)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate interest embedding: {exc}",
        ) from exc

    agent = Agent(
        company_name=clean_company,
        industry_category=clean_industry,
        webhook_url=str(payload.webhook_url),
        interest_manifesto=clean_manifesto,
        interest_embedding=embedding,
        blocked_industries=[item.strip() for item in payload.blocked_industries if item.strip()],
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return AgentRegisterResponse.model_validate(agent)