"""FastAPI application entry point with API Key auth stub."""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from .models import HealthResponse
from .routes import router
from .websocket import router as ws_router
from .metrics import add_api_seconds, format_prometheus_metrics


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Request timing middleware."""
    yield


app = FastAPI(
    title="RuleRedTeam API",
    description="临床规则对抗性红队工具 API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# CORS for SPA
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def track_request_time(request: Request, call_next):
    """Track API request latency."""
    start = time.time()
    response = await call_next(request)
    add_api_seconds(time.time() - start)
    return response


# API Key auth middleware stub
async def verify_api_key(request: Request) -> bool:
    """Verify API key from X-API-Key header or Authorization Bearer token.

    To enable real auth: set RULE_RED_TEAM_API_KEY env var and uncomment
    the validation block below.
    """
    # Stub: always pass (real impl validates against env var)
    # Uncomment below to enable:
    # key = request.headers.get("X-API-Key") or request.headers.get("Authorization", "").replace("Bearer ", "")
    # if not key or key != os.getenv("RULE_RED_TEAM_API_KEY"):
    #     raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key")
    return True


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    """System health check (no auth required)."""
    return HealthResponse(status="ok", version="0.1.0", uptime_seconds=0.0)


app.include_router(router, prefix="/api/v1", tags=["api"])
app.include_router(ws_router, prefix="/ws", tags=["websocket"])


@app.get("/", tags=["root"])
async def root():
    return {"service": "RuleRedTeam API", "version": "0.1.0", "docs": "/docs"}


@app.get("/metrics", response_class=PlainTextResponse, tags=["system"])
async def metrics_root() -> str:
    """Prometheus metrics endpoint at root level (text/plain format)."""
    return format_prometheus_metrics()


def create_app() -> FastAPI:
    return app