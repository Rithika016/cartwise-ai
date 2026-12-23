import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import enforce_rate_limit
from app.api.routes import auth, chat, evaluation, health, orders, products, rag
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.telemetry import REQUEST_COUNT, REQUEST_LATENCY, init_telemetry
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.etl.cli import bootstrap_database

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("cartwise.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_telemetry("cartwise-ai")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        bootstrap_database(db, product_count=500, generate_embeddings=True)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="CartWise AI",
        version="1.0.0",
        description="Intelligent Shopping & Customer Support Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def observability_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - t0
        path = request.url.path
        REQUEST_COUNT.labels(
            method=request.method, path=path, status=str(response.status_code)
        ).inc()
        REQUEST_LATENCY.labels(method=request.method, path=path).observe(elapsed)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": path,
                "status_code": response.status_code,
                "latency_ms": round(elapsed * 1000, 2),
            },
        )
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception):
        logger.exception("unhandled_error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    api_deps = [Depends(enforce_rate_limit)]
    app.include_router(health.router)
    app.include_router(auth.router, prefix="/api/v1", dependencies=api_deps)
    app.include_router(products.router, prefix="/api/v1", dependencies=api_deps)
    app.include_router(rag.router, prefix="/api/v1", dependencies=api_deps)
    app.include_router(orders.router, prefix="/api/v1", dependencies=api_deps)
    app.include_router(chat.router, prefix="/api/v1", dependencies=api_deps)
    app.include_router(evaluation.router, prefix="/api/v1", dependencies=api_deps)

    return app


app = create_app()
