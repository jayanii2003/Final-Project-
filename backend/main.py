"""
Adaptive Exam Generator â€” FastAPI application entrypoint.

Wires the routers, creates the schema, seeds demo data on first run, and exposes
a health endpoint that reports which optional integrations (Firebase, TypingDNA,
LLM generation) are actually live â€” so a deployment can never silently look
fully-featured while running on fallbacks.
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from core.config import settings
from core.crypto import encryption_status
from database.migrate import ensure_schema
from database.session import Base, SessionLocal, describe_database, engine

logging.basicConfig(
    level=logging.INFO if not settings.is_production else logging.WARNING,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger("aeg")

# Importing the models registers every table on ``Base.metadata``.
from models import domain  # noqa: E402,F401
from api import (  # noqa: E402
    adaptive,
    admin,
    analytics,
    auth,
    corpus,
    exam_session,
    exams,
    micro_lesson,
    modules,
    questions,
    reports,
    uploads,
)
from seed import seed_initial_data  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Reconcile the schema, seed, and log the effective configuration."""
    # Not a bare create_all: that adds missing tables but never missing columns,
    # so an existing database created by an earlier version of the models boots
    # straight into "no such column". See database/migrate.py.
    migration = ensure_schema(engine, Base.metadata)
    logger.info("Database ready: %s", describe_database())
    if migration.changed:
        logger.info("Schema migration: %s", migration.to_dict())

    crypto = encryption_status()
    if crypto["available"]:
        logger.info("Biometric encryption: %s", crypto["detail"])
    else:
        logger.error("Biometric encryption UNAVAILABLE: %s", crypto["detail"])

    if settings.SEED_ON_STARTUP:
        db = SessionLocal()
        try:
            summary = seed_initial_data(db)
            if summary:
                logger.info("Seeded: %s", summary)
        except Exception:  # noqa: BLE001 - never block startup on seeding
            db.rollback()
            logger.exception("Seeding failed; continuing with an empty database")
        finally:
            db.close()

    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # Load the embedding model off the critical path. Inline it and startup
    # stalls ~18s; leave it fully lazy and the first retrieval request pays 19s.
    # Warming in the background costs neither.
    from ai.rag.embeddings import warm_encoder_async

    if warm_encoder_async() is not None:
        logger.info("Warming the embedding model in the background…")

    yield
    logger.info("Shutting down")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Adaptive examination platform combining Item Response Theory, "
        "reinforcement learning, keystroke-dynamics biometrics, and "
        "retrieval-augmented micro-lesson generation."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    # Never '*' with allow_credentials=True â€” the browser rejects that
    # combination, and it would also permit any origin to ride the session cookie.
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
    expose_headers=["X-Response-Time-Ms"],
)


@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    """Expose server-side latency so the 3-second requirement is measurable."""
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
    if (
        elapsed_ms > settings.ADAPTIVE_LATENCY_BUDGET_MS
        and request.url.path.startswith("/api/adaptive")
    ):
        logger.warning(
            "%s %s took %.0fms (budget %dms)",
            request.method,
            request.url.path,
            elapsed_ms,
            settings.ADAPTIVE_LATENCY_BUDGET_MS,
        )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log the traceback server-side; return a generic message to the client.

    An unhandled exception must not leak stack traces, SQL, or file paths to a
    browser â€” especially on the auth and biometric routes.
    """
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred.",
            "path": request.url.path,
        },
    )


# â”€â”€ Static uploads â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount(
    "/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads"
)

# â”€â”€ Routers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
app.include_router(auth.router)
app.include_router(modules.router)
app.include_router(questions.router)
app.include_router(exams.router)
app.include_router(adaptive.router)
app.include_router(exam_session.router)
app.include_router(micro_lesson.router)
app.include_router(corpus.router)
app.include_router(analytics.router)
app.include_router(reports.router)
app.include_router(admin.router)
app.include_router(uploads.router)


@app.get("/", tags=["Health"])
def read_root() -> Dict[str, Any]:
    """Service banner."""
    return {
        "message": "Adaptive Exam Generator API",
        "version": settings.APP_VERSION,
        "status": "online",
        "docs": "/docs",
    }


@app.get("/health", tags=["Health"])
def health() -> Dict[str, Any]:
    """Health and capability report.

    Lists which integrations are live and which are running on a fallback, so
    the platform's real assurance level is always inspectable.
    """
    from ai.rag.embeddings import describe_encoder
    from ai.rag.generator import generator_status
    from ai.typingdna import provider_status
    from auth import firebase as firebase_auth

    crypto = encryption_status()
    return {
        "status": "healthy" if crypto["available"] else "degraded",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "database": describe_database(),
        "capabilities": {
            "encryptionAtRest": crypto,
            "firebaseAuth": firebase_auth.status(),
            "typingBiometrics": provider_status(),
            "ragEmbeddings": describe_encoder(),
            "lessonGenerator": generator_status(),
            "reinforcementLearning": {
                "algorithm": settings.RL_ALGORITHM,
                "biometricWeight": settings.ADAPTIVE_BIOMETRIC_WEIGHT,
            },
        },
        "latencyBudgetMs": settings.ADAPTIVE_LATENCY_BUDGET_MS,
    }

