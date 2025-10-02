from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_session
from app.models import ProviderSearchResponse
from app.services.provider_service import ProviderService


router = APIRouter()


@router.get("/", response_model=list[ProviderSearchResponse])
async def search_providers(
    drg: str = Query(..., description="DRG code or description"),
    zip: str = Query(..., description="ZIP code", min_length=5, max_length=5),
    radius_km: float = Query(..., description="Search radius in kilometers", gt=0),
    session: AsyncSession = Depends(get_session)
):
    """
    Search for hospitals offering a given MS-DRG procedure within a radius of a ZIP code.
    Returns results sorted by average_covered_charges (ascending).
    """
    service = ProviderService(session)
    results = await service.search_providers(drg=drg, zip_code=zip, radius_km=radius_km)
    return results
