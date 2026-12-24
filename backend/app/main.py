"""Core API application (FastAPI). Run: ``uvicorn app.main:app`` from ``backend/``."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import API_PREFIX, REPO_ROOT, get_settings
from app.core.db.engine import create_database_engine, create_session_factory
from app.core.errors import install_error_handlers

load_dotenv(REPO_ROOT / ".env")


def build_router() -> APIRouter:
    from app.modules.academics.router import router as academics
    from app.modules.analytics.router import router as analytics
    from app.modules.approvals.router import router as approvals
    from app.modules.community.router import router as community
    from app.modules.grading.router import router as grading
    from app.modules.identity.router import router as identity
    from app.modules.learning.router import router as learning
    from app.modules.ml_results.router import router as ml_results
    from app.modules.registration.router import router as registration
    from app.modules.requests.router import router as requests
    from app.modules.scheduling.router import router as scheduling
    from app.modules.teaching.banks import router as banks
    from app.modules.teaching.router import router as teaching

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/health", tags=["platform"])
    async def health():
        return {"status": "ok"}

    @api.get("/health/ready", tags=["platform"])
    async def ready(request: Request):
        async with request.app.state.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return {"status": "ready"}

    for router in (
        identity, academics, scheduling, registration, teaching, grading, requests, approvals,
        ml_results, learning, banks, community, analytics,
    ):  # fmt: skip
        api.include_router(router)
    return api


def create_app(engine=None) -> FastAPI:
    from app.modules import load_all_models

    load_all_models()  # ORM foreign keys resolve across modules (outbox -> users)
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or create_database_engine(role="api")
        app.state.session_factory = create_session_factory(app.state.engine)
        try:
            yield
        finally:
            if engine is None:
                await app.state.engine.dispose()

    app = FastAPI(
        title="University System Core API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_ids(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        return response

    install_error_handlers(app)
    app.include_router(build_router())
    logging.basicConfig(level=logging.INFO)
    return app


app = create_app()
