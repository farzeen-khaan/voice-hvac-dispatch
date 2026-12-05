"""FastAPI application entry point: `uvicorn app.main:app`."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import router
from app.db import Base, engine
from app.security import check_production_config
from app.voice import router as voice_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    check_production_config()
    Base.metadata.create_all(engine)
    yield


app = FastAPI(
    title="Voice HVAC Dispatch",
    description=(
        "Backend for an AI phone agent that answers calls for an HVAC company: "
        "it triages urgency, keeps customer records and books service jobs."
    ),
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(voice_router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
