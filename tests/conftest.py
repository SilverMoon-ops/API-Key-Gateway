import os
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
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
async def session(migrated: None) -> AsyncIterator[AsyncSession]:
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
