from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, cast, type_coerce
from geoalchemy2.functions import ST_X, ST_Y, ST_Distance, ST_SetSRID, ST_MakePoint, ST_DWithin
from geoalchemy2.types import Geometry, Geography
from app.models import Provider, DRGProcedure, StarRating, ProviderSearchResponse
from typing import Optional


class ProviderService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _get_zipcode_location(self, zip_code: str) -> Optional[tuple[float, float]]:
        # Get the geographic coordinates (lon, lat) for a given ZIP code for now,
        # it would be better to have a separate ZIP code table
        query = select(
            ST_X(cast(Provider.location, Geometry)).label('lon'),
            ST_Y(cast(Provider.location, Geometry)).label('lat')
        ).where(
            and_(
                Provider.zip_code == zip_code,
                Provider.location.isnot(None)
            )
        ).limit(1)

        result = await self.session.execute(query)
        row = result.first()

        if row:
            return (row.lon, row.lat)
        return None

    async def search_providers(
        self,
        drg: str,
        zip_code: str,
        radius_km: float
    ) -> list[ProviderSearchResponse]:
        coords = await self._get_zipcode_location(zip_code)

        if not coords:
            # No providers found in that ZIP code
            return []

        lon, lat = coords

        search_point = ST_SetSRID(ST_MakePoint(lon, lat), 4326)
        radius_meters = radius_km * 1000

        # Calculate distance in km
        distance_expr = (ST_Distance(
            Provider.location,
            type_coerce(search_point, Geography)
        ) / 1000.0).label('distance_km')

        query = select(
            Provider.cms_provider_id,
            Provider.name,
            Provider.city,
            Provider.state,
            Provider.zip_code,
            DRGProcedure.drg_code,
            DRGProcedure.drg_description,
            DRGProcedure.total_discharges,
            DRGProcedure.average_covered_charges,
            DRGProcedure.average_total_payments,
            DRGProcedure.average_medicare_payments,
            StarRating.rating.label('star_rating'),
            distance_expr
        ).select_from(Provider).join(
            DRGProcedure,
            Provider.cms_provider_id == DRGProcedure.cms_provider_id
        ).outerjoin(
            StarRating,
            Provider.cms_provider_id == StarRating.cms_provider_id
        )

        drg_numeric = drg.isdigit()
        if drg_numeric:
            drg_condition = DRGProcedure.drg_code == drg
        else:
            drg_condition = DRGProcedure.drg_description.ilike(f"%{drg}%")

        query = query.where(
            and_(
                drg_condition,
                Provider.location.isnot(None),
                ST_DWithin(
                    Provider.location,
                    type_coerce(search_point, Geography),
                    radius_meters
                )
            )
        ).order_by(DRGProcedure.average_covered_charges.asc())

        result = await self.session.execute(query)
        rows = result.all()

        providers = []
        for row in rows:
            providers.append(ProviderSearchResponse(
                cms_provider_id=row.cms_provider_id,
                name=row.name,
                city=row.city,
                state=row.state,
                zip_code=row.zip_code,
                drg_code=row.drg_code,
                drg_description=row.drg_description,
                total_discharges=row.total_discharges,
                average_covered_charges=row.average_covered_charges,
                average_total_payments=row.average_total_payments,
                average_medicare_payments=row.average_medicare_payments,
                star_rating=row.star_rating,
                distance_km=round(row.distance_km, 2) if row.distance_km else None
            ))

        return providers
