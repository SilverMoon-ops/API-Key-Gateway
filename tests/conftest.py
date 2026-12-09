import os
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Settings requires secrets; give tests throwaway values before app code is imported.
os.environ.setdefault("KEY_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token-0123456789")


def alembic_config() -> Config:
    return Config("alembic.ini")


@pytest.fixture(scope="session")
def migrated() -> None:
    """Build the schema with the real migrations, so tests also prove they work."""
    command.upgrade(alembic_config(), "head")


@pytest.fixture
async def session(clean_db: None) -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is rolled back after each test."""
    from app.config import get_settings

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        outer = await connection.begin()
        db = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield db
        finally:
            await db.close()
            await outer.rollback()
    await engine.dispose()


PEPPER = "test-pepper-0123456789abcdef"
ADMIN_TOKEN = "test-admin-token-0123456789"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}


@pytest.fixture
async def clean_db(migrated: None) -> None:
    """Empty every table except the seeded plans, so API tests start from scratch."""
    from sqlalchemy import text

    from app.config import get_settings

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE usage_events, usage_hourly, api_keys, organizations "
                "RESTART IDENTITY CASCADE"
            )
        )
        await connection.execute(text("DELETE FROM plans WHERE name NOT IN ('free', 'pro')"))
    await engine.dispose()


@pytest.fixture
async def db(clean_db: None) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Sessions that COMMIT, for tests that must change data the running app can see."""
    from app.config import get_settings

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def client(clean_db: None) -> AsyncIterator[AsyncClient]:
    """The real app (real Postgres) driven in-process, lifespan included."""
    from app.config import Settings
    from app.main import create_app

    app = create_app(Settings(key_pepper=PEPPER, admin_token=ADMIN_TOKEN))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http
