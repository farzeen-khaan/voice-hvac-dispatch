"""FastAPI application entry point: `uvicorn app.main:app`."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from app.api import router
from app.db import Base, engine
from app.observability import Span, configure_logging, emit
from app.security import check_production_config, is_production
from app.voice import router as voice_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    check_production_config()
    if not is_production():
        # Zero-setup local runs. In production the schema belongs to Alembic
        # (`alembic upgrade head` runs at deploy time, before traffic).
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


@app.middleware("http")
async def log_requests(request: Request, call_next):
    with Span() as span:
        response = await call_next(request)
    emit(
        "http_request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        ms=span.ms,
        queries=span.queries,
    )
    response.headers["Server-Timing"] = f"app;dur={span.ms}"
    return response


@app.get("/", include_in_schema=False)
def home():
    """The API has no page of its own, so visitors land on the interactive docs."""
    return RedirectResponse("/docs")


@app.get("/health", tags=["meta"])
def health():
    # The deployed commit, so a deploy pipeline can wait until a push is actually live.
    # Vercel sets VERCEL_GIT_COMMIT_SHA; elsewhere set APP_VERSION, or it reads "dev".
    version = os.getenv("VERCEL_GIT_COMMIT_SHA") or os.getenv("APP_VERSION") or "dev"
    return {"status": "ok", "version": version[:7]}
