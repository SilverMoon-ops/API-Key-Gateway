import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.errors import ApiError
from app.models import STATUS_ACTIVE, ApiKey
from app.security import hash_secret, hashes_match, parse_key, tokens_match

_NO_MATCH_HASH = bytes(32)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.sessions
    async with factory() as session:
        yield session


def get_settings_from_app(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_from_app)]


async def require_admin(
    settings: SettingsDep,
    x_admin_token: Annotated[str | None, Header()] = None,
) -> None:
    if x_admin_token is None or not tokens_match(x_admin_token, settings.admin_token):
        raise ApiError(
            401,
            "invalid_admin_token",
            "Missing or invalid admin token.",
            {"WWW-Authenticate": "Admin"},
        )


@dataclass(frozen=True)
class AuthenticatedKey:
    key_id: uuid.UUID
    org_id: uuid.UUID


def _invalid_key() -> ApiError:
    # One answer for every failure (unknown, wrong secret, revoked, expired), so the
    # response never tells an attacker which keys exist or why a key was refused.
    return ApiError(
        401, "invalid_api_key", "Missing or invalid API key.", {"WWW-Authenticate": "Bearer"}
    )


async def authenticate(
    session: SessionDep,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedKey:
    if authorization is None:
        raise _invalid_key()
    scheme, _, token = authorization.partition(" ")
    parsed = parse_key(token.strip()) if scheme.lower() == "bearer" else None
    if parsed is None:
        raise _invalid_key()

    # Hash first, even when the prefix is unknown, so unknown and wrong-secret
    # requests take about the same time.
    candidate = hash_secret(settings.key_pepper, parsed.secret)
    row = (
        await session.execute(
            select(ApiKey.id, ApiKey.org_id, ApiKey.secret_hash).where(
                ApiKey.prefix == parsed.prefix,
                ApiKey.status == STATUS_ACTIVE,
                or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > func.now()),
            )
        )
    ).one_or_none()
    stored = row.secret_hash if row is not None else _NO_MATCH_HASH
    if row is None or not hashes_match(candidate, stored):
        raise _invalid_key()
    return AuthenticatedKey(key_id=row.id, org_id=row.org_id)


AdminDep = Depends(require_admin)
AuthDep = Annotated[AuthenticatedKey, Depends(authenticate)]
