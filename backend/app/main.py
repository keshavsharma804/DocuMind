import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.generation import router as generation_router
from app.api.health import router as health_router
from app.api.ingestion import router as ingestion_router
from app.api.intelligence import router as intelligence_router
from app.api.jobs import router as jobs_router
from app.api.planning import router as planning_router
from app.api.projects import router as projects_router
from app.api.retrieval import router as retrieval_router
from app.auth.errors import AuthError
from app.auth.security import enforce_rate_limit
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db import create_engine
from app.generation.errors import GenerationError
from app.generation.providers import GenerationProvider
from app.intelligence.errors import IntelligenceError
from app.planning.errors import PlanningError
from app.planning.providers import PlanningProvider
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.errors import RetrievalError
from app.retrieval.reranker import RerankerProvider

logger = logging.getLogger(__name__)

_GENERAL_RATE_LIMIT_PATH_PREFIXES = ("/api/v1/",)
_GENERAL_RATE_LIMIT_EXCLUDE_PREFIXES = (
    "/api/v1/auth/",
    "/api/v1/health/",
    "/api/v1/document-types",
)


def _is_general_rate_limited_path(path: str) -> bool:
    if not path.startswith(_GENERAL_RATE_LIMIT_PATH_PREFIXES):
        return False
    for excluded in _GENERAL_RATE_LIMIT_EXCLUDE_PREFIXES:
        if path.startswith(excluded):
            return False
    return True


def create_app(
    settings: Settings | None = None,
    *,
    planning_provider: PlanningProvider | None = None,
    generation_provider: GenerationProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    reranker_provider: RerankerProvider | None = None,
) -> FastAPI:
    config = settings or get_settings()
    configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = config
        app.state.planning_provider = planning_provider
        app.state.generation_provider = generation_provider
        app.state.embedding_provider = embedding_provider
        app.state.reranker_provider = reranker_provider
        app.state.engine = create_engine(config)
        app.state.session_factory = async_sessionmaker(app.state.engine, expire_on_commit=False)
        app.state.redis = Redis(
            host=config.redis_host,
            port=config.redis_port,
            socket_connect_timeout=3,
            socket_timeout=3,
            decode_responses=True,
        )
        logger.info("application_started")
        try:
            yield
        finally:
            await app.state.redis.aclose()
            await app.state.engine.dispose()
            logger.info("application_stopped")

    app = FastAPI(title="DocuMind API", version="0.7.1", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "Authorization", "X-CSRF-Token"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def general_rate_limit(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Redis-backed fixed-window rate limiter for general API endpoints.

        Excludes auth endpoints (own per-bucket limits) and health endpoints.
        Degrades gracefully (allows request) if Redis is unavailable.
        """
        if _is_general_rate_limited_path(request.url.path):
            settings: Settings = request.app.state.settings
            await enforce_rate_limit(
                request,
                bucket="general_api",
                limit=settings.general_api_rate_limit_per_minute,
            )
        return await call_next(request)

    @app.middleware("http")
    async def observe_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.request_id = str(uuid4())
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                "unhandled_exception",
                extra={
                    "request_id": request.state.request_id,
                    "error_type": type(exc).__name__,
                },
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {"code": "internal_error", "message": "An unexpected error occurred."},
                    "request_id": request.state.request_id,
                },
            )
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers[
            "Content-Security-Policy"
        ] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self';"
        )
        logger.info(
            "http_request",
            extra={
                "request_id": request.state.request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 2),
            },
        )
        return response

    @app.exception_handler(AuthError)
    async def handle_auth(request: Request, exc: AuthError) -> JSONResponse:
        logger.warning(
            "auth_error",
            extra={
                "request_id": request.state.request_id,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(PlanningError)
    async def handle_planning(request: Request, exc: PlanningError) -> JSONResponse:
        logger.warning(
            "planning_error",
            extra={
                "request_id": request.state.request_id,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(GenerationError)
    async def handle_generation(request: Request, exc: GenerationError) -> JSONResponse:
        logger.warning(
            "generation_error",
            extra={
                "request_id": request.state.request_id,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(RetrievalError)
    async def handle_retrieval(request: Request, exc: RetrievalError) -> JSONResponse:
        logger.warning(
            "retrieval_error",
            extra={
                "request_id": request.state.request_id,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(IntelligenceError)
    async def handle_intelligence(request: Request, exc: IntelligenceError) -> JSONResponse:
        logger.warning(
            "intelligence_error",
            extra={
                "request_id": request.state.request_id,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={
                "error": {"code": "http_error", "message": str(exc.detail)},
                "request_id": request.state.request_id,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {"code": "validation_error", "message": "Request validation failed."},
                "request_id": request.state.request_id,
            },
        )

    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(projects_router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(ingestion_router, prefix="/api/v1")
    app.include_router(planning_router, prefix="/api/v1")
    app.include_router(intelligence_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(generation_router, prefix="/api/v1")
    app.include_router(retrieval_router, prefix="/api/v1")
    return app
