from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_session
from app.models import AskRequest, AskResponse
from app.services.ai_service import AIService


router = APIRouter()


@router.post("/", response_model=AskResponse)
async def ask_question(
    request: AskRequest,
    session: AsyncSession = Depends(get_session)
):
    """
    Natural language interface for querying hospital data.
    Uses AI to understand questions and provide grounded answers.
    """
    service = AIService(session)
    response = await service.process_question(request.question)
    return response
