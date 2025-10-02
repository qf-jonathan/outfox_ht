from sqlalchemy.ext.asyncio import AsyncSession
from pydantic_ai import Agent, RunContext
from app.models import AskResponse, ProviderSearchResponse
from app.services.provider_service import ProviderService
from app.config import settings
from pydantic import BaseModel
from typing import Optional
import os

SYSTEM_PROMPT = """
You are a helpful assistant that helps users find hospitals and information about medical procedures.

You can search for hospitals by DRG code or procedure description within a radius of a ZIP code.

When users ask about:
- Cheapest/affordable options: Search and focus on lowest prices
- Best rated/quality: Search and focus on highest ratings
- Specific procedures: Use DRG codes or procedure names

Always provide clear, helpful answers with specific data when available.

If a question is out of scope (weather, news, unrelated topics), politely explain you can only help with hospital and medical procedure information."""


class HospitalSearchDeps(BaseModel):
    """Dependencies for the hospital search agent"""
    model_config = {"arbitrary_types_allowed": True}

    provider_service: ProviderService


class AIService:
    """Service for AI-powered natural language queries using PydanticAI"""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.provider_service = ProviderService(session)

        os.environ['OPENAI_API_KEY'] = settings.openai_api_key

        self.agent = Agent(
            model='openai:gpt-4o-mini',
            system_prompt=SYSTEM_PROMPT,
            deps_type=HospitalSearchDeps,
            retries=1
        )

        @self.agent.tool
        async def search_hospitals(
            ctx: RunContext[HospitalSearchDeps],
            drg: str,
            zip_code: str,
            radius_km: float = 50.0
        ) -> list[ProviderSearchResponse]:
            """
            Search for hospitals offering a specific DRG procedure within a radius of a ZIP code.

            Args:
                drg: DRG code (e.g., "470") or procedure description (e.g., "knee replacement", "heart surgery")
                zip_code: 5-digit ZIP code to search near
                radius_km: Search radius in kilometers (default: 50km)

            Returns:
                List of hospitals sorted by price (lowest first)
            """
            results = await ctx.deps.provider_service.search_providers(
                drg=drg,
                zip_code=zip_code,
                radius_km=radius_km
            )
            return results

    async def process_question(self, question: str) -> AskResponse:
        try:
            # Create dependencies
            deps = HospitalSearchDeps(provider_service=self.provider_service)

            # Run the agent
            result = await self.agent.run(question, deps=deps)

            # Extract data used from tool calls if available
            data_used = []
            if result.all_messages():
                for msg in result.all_messages():
                    if hasattr(msg, 'parts'):
                        for part in msg.parts:
                            if hasattr(part, 'content') and isinstance(part.content, list):
                                # Extract provider data from tool results
                                for item in part.content[:5]:  # Limit to top 5
                                    if isinstance(item, ProviderSearchResponse):
                                        data_used.append(item)

            return AskResponse(
                answer=str(result.output),
                data_used=data_used if data_used else None
            )

        except Exception as e:
            return AskResponse(
                answer=f"I encountered an error: {str(e)}. Please ask about hospital procedures, costs, or quality ratings.",
                data_used=None
            )
