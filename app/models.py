from typing import Optional
from sqlmodel import Field, SQLModel, Column, Index
from sqlalchemy import DateTime
from geoalchemy2 import Geography
from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return current UTC time as timezone-aware datetime"""
    return datetime.now(timezone.utc)


# Database Models
class Provider(SQLModel, table=True):
    """Hospital/Provider information"""
    __tablename__ = "providers"

    id: Optional[int] = Field(default=None, primary_key=True)
    cms_provider_id: str = Field(unique=True, index=True, description="CMS provider ID (Rndrng_Prvdr_CCN)")
    name: str = Field(description="Hospital name")
    city: str
    state: str = Field(index=True)
    zip_code: str = Field(index=True, description="5-digit ZIP code")
    address: Optional[str] = None
    state_fips: Optional[str] = None
    state_abbr: Optional[str] = None
    ruca_code: Optional[str] = None
    ruca_description: Optional[str] = None

    # PostGIS geography point (lon, lat)
    location: Optional[str] = Field(
        default=None,
        sa_column=Column(Geography(geometry_type="POINT", srid=4326)),
        description="Geographic coordinates for distance calculations"
    )

    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True))
    )


class DRGProcedure(SQLModel, table=True):
    """MS-DRG procedure data for each provider"""
    __tablename__ = "drg_procedures"

    id: Optional[int] = Field(default=None, primary_key=True)
    cms_provider_id: str = Field(foreign_key="providers.cms_provider_id", index=True)
    drg_code: str = Field(index=True, description="DRG code (e.g., '470')")
    drg_description: str = Field(index=True, description="DRG description for ILIKE search")
    total_discharges: int = Field(description="Number of discharges/volume")
    average_covered_charges: float = Field(description="Average hospital bill")
    average_total_payments: float = Field(description="Total payments")
    average_medicare_payments: float = Field(description="Medicare payments")

    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True))
    )


class StarRating(SQLModel, table=True):
    """Mock star ratings for providers (1-10 scale)"""
    __tablename__ = "star_ratings"

    id: Optional[int] = Field(default=None, primary_key=True)
    cms_provider_id: str = Field(foreign_key="providers.cms_provider_id", unique=True, index=True)
    rating: float = Field(ge=1.0, le=10.0, description="Star rating (1-10)")
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True))
    )


# API Response Models
class ProviderSearchResponse(SQLModel):
    """Response model for provider search"""
    cms_provider_id: str
    name: str
    city: str
    state: str
    zip_code: str
    drg_code: str
    drg_description: str
    total_discharges: int
    average_covered_charges: float
    average_total_payments: float
    average_medicare_payments: float
    star_rating: Optional[float] = None
    distance_km: Optional[float] = None


class AskRequest(SQLModel):
    """Request model for AI assistant"""
    question: str = Field(min_length=1, max_length=1000)


class AskResponse(SQLModel):
    """Response model for AI assistant"""
    answer: str
    data_used: Optional[list[ProviderSearchResponse]] = None
