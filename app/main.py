from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api import admin, quote
from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.errors import ApiError


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine: AsyncEngine = make_engine(cfg.database_url)
        app.state.engine = engine
        app.state.sessions = make_session_factory(engine)
        app.state.redis = Redis.from_url(cfg.redis_url, decode_responses=True)
        try:
            yield
        finally:
            await app.state.redis.aclose()
            await engine.dispose()

    app = FastAPI(title="API-key gateway", lifespan=lifespan)
    app.state.settings = cfg
    app.include_router(admin.router)
    app.include_router(quote.router)

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=exc.headers,
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Liveness: the process is up. Does not touch Postgres or Redis."""
        return {"status": "ok", "instance": cfg.instance_id}

    @app.get("/readyz")
    async def readyz(response: Response) -> dict[str, str]:
        """Readiness: Postgres and Redis both answer."""
        problems: dict[str, str] = {}
        sessions: async_sessionmaker[AsyncSession] = app.state.sessions
        redis: Redis = app.state.redis
        try:
            async with sessions() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:
            problems["postgres"] = type(exc).__name__
        try:
            await redis.ping()
        except Exception as exc:
            problems["redis"] = type(exc).__name__
        if problems:
            response.status_code = 503
            return {"status": "unavailable", **problems}
        return {"status": "ready", "instance": cfg.instance_id}

    return app
