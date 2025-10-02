#!/usr/bin/env python3
"""
ETL script for loading hospital data from CSV and geocoding locations.

Commands:
    python etl.py import-data --file example.csv    # Import data from CSV
    python etl.py geocode                            # Geocode addresses
    python etl.py generate-ratings                   # Generate mock star ratings
    python etl.py full-load --file example.csv       # Run all steps
"""

import asyncio
import random
from pathlib import Path

import pandas as pd
import typer
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.config import settings
from app.models import Provider, DRGProcedure, StarRating, SQLModel

app = typer.Typer()


GEOCODING_DELAY_SECONDS = 1.0
GEOCODING_COMMIT_EVERY = 10
GEOCODING_TIMEOUT = 10
RATING_SEED = 42
RATING_MEAN = 7.0
RATING_STD = 1.5


engine = create_async_engine(settings.database_url, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def create_tables():
    """Create database tables if they don't exist"""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


@app.command()
def import_data(
    file: str = typer.Option(..., "--file", "-f", help="Path to CSV file to import"),
):
    """Import provider and DRG procedure data from CSV file"""
    asyncio.run(_import_data(file))


async def _import_data(file_path: str):
    """Async implementation of import_data"""
    file = Path(file_path)
    if not file.exists():
        typer.echo(f"Error: File '{file_path}' not found", err=True)
        raise typer.Exit(1)

    typer.echo(f"Reading CSV file: {file_path}")

    # Try different encodings to handle various CSV formats
    encodings = ['utf-8', 'latin1', 'iso-8859-1', 'cp1252']
    df = None

    for encoding in encodings:
        try:
            typer.echo(f"  Trying encoding: {encoding}")
            df = pd.read_csv(file_path, encoding=encoding)
            typer.echo(f"  Successfully read with {encoding} encoding")
            break
        except UnicodeDecodeError:
            typer.echo(f"  Failed with {encoding}, trying next...")
            continue

    if df is None:
        typer.echo(f"Error: Could not read CSV file with any supported encoding", err=True)
        raise typer.Exit(1)

    typer.echo(f"Found {len(df)} rows in CSV")

    # Create tables
    await create_tables()
    typer.echo("Database tables created/verified")

    async with AsyncSessionLocal() as session:
        typer.echo("Cleaning data...")

        provider_data = df.groupby('Rndrng_Prvdr_CCN').first().reset_index()

        typer.echo(f"Processing {len(provider_data)} unique providers...")

        result = await session.execute(select(Provider.cms_provider_id))
        existing_provider_ids = set(result.scalars().all())

        providers_to_insert = []
        providers_skipped = 0

        for _, row in provider_data.iterrows():
            provider_id = str(row['Rndrng_Prvdr_CCN'])

            if provider_id in existing_provider_ids:
                providers_skipped += 1
                continue

            provider = Provider(
                cms_provider_id=provider_id,
                name=str(row['Rndrng_Prvdr_Org_Name']),
                city=str(row['Rndrng_Prvdr_City']),
                state=str(row['Rndrng_Prvdr_State_Abrvtn']) if pd.notna(row.get('Rndrng_Prvdr_State_Abrvtn')) else '',
                zip_code=str(row['Rndrng_Prvdr_Zip5']).zfill(5),
                address=str(row['Rndrng_Prvdr_St']) if pd.notna(row.get('Rndrng_Prvdr_St')) else '',
                state_fips=str(row['Rndrng_Prvdr_State_FIPS']).zfill(2) if pd.notna(row.get('Rndrng_Prvdr_State_FIPS')) else None,
                state_abbr=str(row['Rndrng_Prvdr_State_Abrvtn']) if pd.notna(row.get('Rndrng_Prvdr_State_Abrvtn')) else None,
                ruca_code=str(row['Rndrng_Prvdr_RUCA']) if pd.notna(row.get('Rndrng_Prvdr_RUCA')) else None,
                ruca_description=str(row['Rndrng_Prvdr_RUCA_Desc']) if pd.notna(row.get('Rndrng_Prvdr_RUCA_Desc')) else None,
                location=None  # Will be geocoded later
            )
            providers_to_insert.append(provider)

        if providers_to_insert:
            session.add_all(providers_to_insert)
            await session.commit()

        providers_created = len(providers_to_insert)
        typer.echo(f"Providers: {providers_created} created, {providers_skipped} already existed")

        typer.echo(f"Processing {len(df)} DRG procedure records...")

        result = await session.execute(
            select(DRGProcedure.cms_provider_id, DRGProcedure.drg_code)
        )
        existing_drg_keys = set((row[0], row[1]) for row in result.all())

        drg_to_insert = []
        drg_skipped = 0

        for _, row in df.iterrows():
            provider_id = str(row['Rndrng_Prvdr_CCN'])
            drg_code = str(row['DRG_Cd'])

            if (provider_id, drg_code) in existing_drg_keys:
                drg_skipped += 1
                continue

            drg = DRGProcedure(
                cms_provider_id=provider_id,
                drg_code=drg_code,
                drg_description=str(row['DRG_Desc']),
                total_discharges=int(row['Tot_Dschrgs']),
                average_covered_charges=float(row['Avg_Submtd_Cvrd_Chrg']),
                average_total_payments=float(row['Avg_Tot_Pymt_Amt']),
                average_medicare_payments=float(row['Avg_Mdcr_Pymt_Amt'])
            )
            drg_to_insert.append(drg)

        if drg_to_insert:
            session.add_all(drg_to_insert)
            await session.commit()

        drg_created = len(drg_to_insert)
        typer.echo(f"DRG Procedures: {drg_created} created, {drg_skipped} already existed")

    typer.echo("Import completed successfully!")
    typer.echo("Next step: Run 'python etl.py geocode' to add location data")


@app.command()
def geocode():
    """Geocode provider addresses to geographic coordinates using Nominatim"""
    asyncio.run(_geocode())


async def _geocode():
    """Async implementation of geocode"""
    typer.echo("Starting geocoding process with Nominatim...")
    typer.echo(f"Configuration: delay={GEOCODING_DELAY_SECONDS}s, commit_every={GEOCODING_COMMIT_EVERY}, timeout={GEOCODING_TIMEOUT}s")

    geolocator = Nominatim(user_agent="outfox_ht_geocoder")

    async with AsyncSessionLocal() as session:
        query = select(Provider).where(Provider.location.is_(None))
        result = await session.execute(query)
        providers = result.scalars().all()

        typer.echo(f"Found {len(providers)} providers to geocode")

        if not providers:
            typer.echo("All providers already geocoded!")
            return

        geocoded = 0
        failed = 0

        for i, provider in enumerate(providers, 1):
            try:
                # Build full address
                addr_parts = []
                if provider.address:
                    addr_parts.append(provider.address)
                if provider.city:
                    addr_parts.append(provider.city)
                if provider.state:
                    addr_parts.append(provider.state)
                if provider.zip_code:
                    addr_parts.append(provider.zip_code)
                addr_parts.append("USA")

                location_str = ", ".join(addr_parts)

                typer.echo(f"[{i}/{len(providers)}] Geocoding {provider.name}...")
                typer.echo(f"  Address: {location_str}")

                location = geolocator.geocode(location_str, timeout=GEOCODING_TIMEOUT)

                if location:
                    point_wkt = f"SRID=4326;POINT({location.longitude} {location.latitude})"

                    await session.execute(
                        text("UPDATE providers SET location = ST_GeogFromText(:wkt) WHERE id = :id"),
                        {"wkt": point_wkt, "id": provider.id}
                    )

                    geocoded += 1
                    typer.echo(f"  Success: {location.latitude:.4f}, {location.longitude:.4f}")
                else:
                    failed += 1
                    typer.echo(f"  Failed: No location found")

                # Commit progress periodically to avoid losing data
                if i % GEOCODING_COMMIT_EVERY == 0:
                    await session.commit()
                    typer.echo(f"  Progress saved (processed {i}/{len(providers)} providers)")

                # Rate limiting to respect Nominatim usage policy
                if i < len(providers):
                    await asyncio.sleep(GEOCODING_DELAY_SECONDS)

            except (GeocoderTimedOut, GeocoderServiceError) as e:
                failed += 1
                typer.echo(f"  Error: {e}")
            except Exception as e:
                failed += 1
                typer.echo(f"  Unexpected error: {e}")

        await session.commit()

        typer.echo(f"\nGeocoding completed!")
        typer.echo(f"Successful: {geocoded}")
        typer.echo(f"Failed: {failed}")


@app.command()
def generate_ratings():
    """Generate mock star ratings (1-10) for all providers"""
    asyncio.run(_generate_ratings())


async def _generate_ratings():
    """Async implementation of generate_ratings"""
    typer.echo("Generating mock star ratings...")
    typer.echo(f"Configuration: seed={RATING_SEED}, mean={RATING_MEAN}, std={RATING_STD}")

    random.seed(RATING_SEED)

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Provider))
        providers = result.scalars().all()

        typer.echo(f"Found {len(providers)} providers")

        created = 0
        skipped = 0

        for provider in providers:
            result = await session.execute(
                select(StarRating).where(StarRating.cms_provider_id == provider.cms_provider_id)
            )
            existing = result.scalar_one_or_none()

            if existing:
                skipped += 1
                continue

            rating = random.normalvariate(RATING_MEAN, RATING_STD)
            rating = max(1.0, min(10.0, rating))
            rating = round(rating, 1)

            star_rating = StarRating(
                cms_provider_id=provider.cms_provider_id,
                rating=rating
            )
            session.add(star_rating)
            created += 1

        await session.commit()

        typer.echo(f"Star Ratings: {created} created, {skipped} already existed")
        typer.echo(f"Rating generation completed!")


@app.command()
def full_load(
    file: str = typer.Option(..., "--file", "-f", help="Path to CSV file to import")
):
    """Run complete ETL pipeline: import, geocode, and generate ratings"""
    typer.echo("Starting full ETL pipeline...\n")

    typer.echo("=" * 60)
    typer.echo("STEP 1: IMPORT DATA")
    typer.echo("=" * 60)
    asyncio.run(_import_data(file))

    typer.echo("\n" + "=" * 60)
    typer.echo("STEP 2: GEOCODE LOCATIONS")
    typer.echo("=" * 60)
    asyncio.run(_geocode())

    typer.echo("\n" + "=" * 60)
    typer.echo("STEP 3: GENERATE STAR RATINGS")
    typer.echo("=" * 60)
    asyncio.run(_generate_ratings())

    typer.echo("\n" + "=" * 60)
    typer.echo("FULL ETL PIPELINE COMPLETED!")
    typer.echo("=" * 60)


if __name__ == "__main__":
    app()
