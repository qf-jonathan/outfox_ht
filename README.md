# OUTFOX HT - Hospital Search API

A FastAPI-based hospital search service that enables patients to search for hospitals by MS-DRG procedures, location, and get AI-powered assistance for natural language queries about hospital costs and quality.

## Features

- **Provider Search**: Search hospitals by DRG code or procedure description within a radius
- **Geospatial Queries**: PostGIS-powered distance calculations and radius searches
- **AI Assistant**: Natural language queries using PydanticAI with OpenAI GPT-4
- **Price Comparison**: View estimated charges, payments, and Medicare reimbursements
- **Quality Ratings**: Mock star ratings (1-10 scale) for hospital comparison

## Tech Stack

- **Framework**: FastAPI (async)
- **Database**: PostgreSQL 16 + PostGIS 3.4
- **ORM**: SQLModel (SQLAlchemy + Pydantic)
- **AI**: PydanticAI with OpenAI GPT-4o-mini
- **Geocoding**: Nominatim (geopy)
- **Package Manager**: UV
- **Python**: 3.11+

## Architecture

```
outfox_ht/
├── app/
│   ├── main.py              # FastAPI application entry point
│   ├── config.py            # Settings from .env
│   ├── database.py          # Database connection and session
│   ├── models.py            # SQLModel database models
│   ├── api/
│   │   ├── providers.py     # GET /providers endpoint
│   │   └── ask.py           # POST /ask endpoint
│   └── services/
│       ├── provider_service.py  # Provider search with PostGIS
│       └── ai_service.py        # AI assistant with PydanticAI
├── etl.py                   # ETL script for data import
├── docker-compose.yml       # PostgreSQL + PostGIS container
└── pyproject.toml           # Dependencies
```

## Setup Instructions

### 1. Prerequisites

- Python 3.11+
- Docker and Docker Compose
- UV package manager
- OpenAI API key

### 2. Install UV

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 3. Clone and Setup

```bash
cd outfox_ht
uv sync
```

### 4. Configure Environment

Create `.env` file:

```bash
cp .env.example .env
```

Edit `.env` and add your OpenAI API key:

```
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/outfox_ht
OPENAI_API_KEY=your_openai_api_key_here
```

### 5. Start Database

```bash
docker-compose up -d
```

### 6. Load Data

```bash
# Full ETL pipeline (import + geocode + ratings)
uv run python etl.py full-load --file example.csv

# Or run steps individually:
uv run python etl.py import-data --file example.csv
uv run python etl.py geocode
uv run python etl.py generate-ratings
```

**⚠️ Important**: Geocoding can take significant time due to Nominatim's rate limiting:
- Nominatim enforces a strict 1 request per second rate limit
- The ETL script includes a 1-second delay between geocoding requests to comply
- **Expect ~1 hour per 1000 providers** to geocode
- Progress is committed every 10 providers, so you can safely cancel (Ctrl+C) and resume later
- The geocoding step only processes providers that don't already have location data

### 7. Start API Server

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## API Endpoints

### GET /

Health check and API information.

```bash
curl http://localhost:8000/
```

### GET /providers

Search providers by DRG code or procedure description.

**Query Parameters:**
- `drg` (required): DRG code (e.g., "470") or description (e.g., "knee replacement")
- `zip` (required): 5-digit ZIP code
- `radius_km` (optional): Search radius in kilometers (default: 50)

**Examples:**

```bash
# Search by DRG code
curl "http://localhost:8000/providers/?drg=470&zip=99508&radius_km=50"

# Search by procedure description
curl "http://localhost:8000/providers/?drg=sepsis&zip=99508&radius_km=100"

# Search for knee replacement
curl "http://localhost:8000/providers/?drg=knee%20replacement&zip=90210&radius_km=25"
```

**Response:**

```json
[
  {
    "cms_provider_id": "20026",
    "name": "Alaska Native Medical Center",
    "city": "Anchorage",
    "state": "AK",
    "zip_code": "99508",
    "drg_code": "470",
    "drg_description": "MAJOR HIP AND KNEE JOINT REPLACEMENT...",
    "total_discharges": 94,
    "average_covered_charges": 72564.16,
    "average_total_payments": 24297.90,
    "average_medicare_payments": 21225.43,
    "star_rating": 7.5,
    "distance_km": 1.15
  }
]
```

### POST /ask

AI-powered natural language queries about hospitals.

**Request Body:**

```json
{
  "question": "What are the cheapest hospitals for knee replacement near 99508?"
}
```

**Examples:**

```bash
# Find cheapest hospitals
curl -X POST http://localhost:8000/ask/ \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the cheapest hospitals for knee replacement near 99508?"}'

# Find best rated hospitals
curl -X POST http://localhost:8000/ask/ \
  -H "Content-Type: application/json" \
  -d '{"question": "Show me the highest rated hospitals for heart surgery in 90210"}'

# Compare options
curl -X POST http://localhost:8000/ask/ \
  -H "Content-Type: application/json" \
  -d '{"question": "Compare hospitals for sepsis treatment within 100km of 99508"}'
```

**Response:**

```json
{
  "answer": "Here are the cheapest hospitals for knee replacement near ZIP code 99508:\n\n1. **Alaska Regional Hospital**\n   - Average Total Payments: $18,978.71\n   - Distance: 2.64 km\n\n2. **Alaska Native Medical Center**\n   - Average Total Payments: $24,297.90\n   - Distance: 1.15 km",
  "data_used": [
    {
      "cms_provider_id": "20017",
      "name": "Alaska Regional Hospital",
      "average_covered_charges": 147102.98,
      "average_total_payments": 18978.71,
      "distance_km": 2.64
    }
  ]
}
```

## Interactive API Documentation

FastAPI provides automatic interactive documentation:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## ETL Configuration

ETL constants can be modified in `etl.py`:

```python
GEOCODING_DELAY_SECONDS = 1.0   # Delay between Nominatim requests
GEOCODING_COMMIT_EVERY = 10     # Commit progress every N providers
GEOCODING_TIMEOUT = 10          # Request timeout in seconds
RATING_SEED = 42                # Random seed for reproducible ratings
RATING_MEAN = 7.0               # Mean rating (normal distribution)
RATING_STD = 1.5                # Standard deviation
```

## Database Schema

### Tables

**providers**: Hospital/provider information
- `cms_provider_id` (PK): CMS provider identifier
- `name`: Hospital name
- `city`, `state`, `zip_code`: Location details
- `location`: PostGIS geography point (WGS84)
- `created_at`: Timestamp with timezone

**drg_procedures**: DRG procedure data per provider
- `id` (PK): Auto-increment
- `cms_provider_id` (FK): Links to providers
- `drg_code`: DRG code (e.g., "470")
- `drg_description`: Procedure description
- `total_discharges`: Number of discharges
- `average_covered_charges`: Average billed charges
- `average_total_payments`: Average total payments
- `average_medicare_payments`: Average Medicare payments

**star_ratings**: Mock quality ratings
- `id` (PK): Auto-increment
- `cms_provider_id` (FK): Links to providers
- `rating`: Float (1.0-10.0)

### Indexes

- `idx_drg_code`: B-tree on `drg_procedures.drg_code`
- `idx_drg_description`: GIN (trigram) on `drg_procedures.drg_description`
- `idx_provider_location`: GIST on `providers.location`

## Design Decisions

### 1. SQLAlchemy Expressions vs Raw SQL

The provider service uses SQLAlchemy Core expressions with GeoAlchemy2 for type safety and maintainability:

```python
# Using SQLAlchemy expressions
query = select(
    Provider.cms_provider_id,
    DRGProcedure.drg_code,
    ST_Distance(Provider.location, search_point).label('distance_km')
).where(
    and_(
        DRGProcedure.drg_code == drg,
        ST_DWithin(Provider.location, search_point, radius_meters)
    )
)
```

### 2. Geography vs Geometry

PostGIS Geography type is used for accurate distance calculations on the earth's surface (vs planar geometry).

### 3. PydanticAI Agent Architecture

The AI service uses PydanticAI's agent pattern with tool/function calling:
- Agent maintains conversation context
- Tools are registered as async functions
- Dependencies injected via `HospitalSearchDeps`
- Type-safe with Pydantic validation

### 4. Async Throughout

All database operations and API endpoints use async/await for better concurrency and performance.

### 5. Environment-Based Configuration

Settings are loaded from `.env` using `pydantic-settings` for type-safe configuration management.

### 6. Bulk Operations in ETL

ETL uses bulk inserts and periodic commits to handle large datasets efficiently while maintaining progress checkpoints.

## Example Use Cases

### 1. Patient Looking for Affordable Care

```bash
curl -X POST http://localhost:8000/ask/ \
  -H "Content-Type: application/json" \
  -d '{"question": "I need affordable knee replacement surgery near 99508. What are my options?"}'
```

### 2. Comparing Nearby Hospitals

```bash
curl "http://localhost:8000/providers/?drg=470&zip=99508&radius_km=25" | jq '.[0:5]'
```

### 3. Finding Specialists

```bash
curl -X POST http://localhost:8000/ask/ \
  -H "Content-Type: application/json" \
  -d '{"question": "Which hospitals near 90210 specialize in cardiac procedures?"}'
```

## Development

### Run Tests

```bash
# Start server in background
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 &

# Test endpoints
curl http://localhost:8000/
curl "http://localhost:8000/providers/?drg=470&zip=99508&radius_km=50"
```

### Database Migrations

For schema changes, update `app/models.py` and restart the app. SQLModel will create tables automatically on startup.

### Adding New DRG Codes

Import additional CSV files:

```bash
uv run python etl.py import-data --file new_data.csv
uv run python etl.py geocode  # Only for new providers
```

## Troubleshooting

### Geocoding Timeout

If geocoding fails, increase timeout:

```python
# In etl.py
GEOCODING_TIMEOUT = 20
```

### OpenAI API Errors

Ensure your API key is set in `.env` and has sufficient credits.

### Database Connection Issues

Check PostgreSQL is running:

```bash
docker-compose ps
docker-compose logs postgres
```

### No Results from Search

- Verify data was imported: `SELECT COUNT(*) FROM providers;`
- Check geocoding completed: `SELECT COUNT(*) FROM providers WHERE location IS NOT NULL;`
- Expand search radius or try different ZIP codes

## License

This project is for demonstration purposes.

## Credits

- MS-DRG data from CMS (Centers for Medicare & Medicaid Services)
- Geocoding via Nominatim (OpenStreetMap)
- AI powered by OpenAI GPT-4o-mini
