from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.database import create_db_and_tables
from app.api import providers, ask


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    yield


app = FastAPI(
    title="OUTFOX HT - Hospital Search API",
    description="Search hospitals by MS-DRG procedures and get AI-powered assistance",
    version="0.1.0",
    lifespan=lifespan,
)


app.include_router(providers.router, prefix="/providers", tags=["providers"])
app.include_router(ask.router, prefix="/ask", tags=["ai-assistant"])


@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "message": "OUTFOX HT API",
        "status": "running",
        "endpoints": {
            "providers": "/providers?drg={code_or_description}&zip={zipcode}&radius_km={radius}",
            "ask": "POST /ask with JSON body: {\"question\": \"your question here\"}"
        }
    }
