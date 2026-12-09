from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import STATUS_REVOKED, ApiKey
from tests.helpers import bearer, make_key, make_org


async def test_a_created_key_can_call_the_quote_endpoint(client: AsyncClient) -> None:
    org = await make_org(client)
    key = await make_key(client, org["id"])
    response = await client.get("/v1/quote", headers=bearer(key["key"]))
    assert response.status_code == 200
    assert set(response.json()) == {"quote", "author"}


async def test_the_full_key_is_only_ever_returned_at_creation(client: AsyncClient) -> None:
    org = await make_org(client)
    key = await make_key(client, org["id"])
    assert key["key"].startswith(f"qk_{key['prefix']}_")
    assert key["key"] not in (await client.get("/healthz")).text


def _all_failures() -> list[tuple[str, dict[str, str]]]:
    zeros = "0" * 64
    return [
        ("no header", {}),
        ("wrong scheme", {"Authorization": f"Basic qk_deadbeef_{zeros}"}),
        ("not a key", {"Authorization": "Bearer hello"}),
        ("unknown prefix", {"Authorization": f"Bearer qk_deadbeef_{zeros}"}),
    ]


@pytest.mark.parametrize(("label", "headers"), _all_failures())
async def test_bad_credentials_get_the_same_401(
    client: AsyncClient, label: str, headers: dict[str, str]
) -> None:
    response = await client.get("/v1/quote", headers=headers)
    assert response.status_code == 401, label
    assert response.json() == {
        "error": {"code": "invalid_api_key", "message": "Missing or invalid API key."}
    }
    assert response.headers["www-authenticate"] == "Bearer"


async def test_right_prefix_wrong_secret_gets_the_same_401(client: AsyncClient) -> None:
    org = await make_org(client)
    key = await make_key(client, org["id"])
    forged = f"qk_{key['prefix']}_{'0' * 64}"
    response = await client.get("/v1/quote", headers=bearer(forged))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"


async def test_a_revoked_key_is_refused(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    org = await make_org(client)
    key = await make_key(client, org["id"])
    assert (await client.get("/v1/quote", headers=bearer(key["key"]))).status_code == 200
    async with db() as session:
        await session.execute(
            update(ApiKey).values(status=STATUS_REVOKED, revoked_at=datetime.now(UTC))
        )
        await session.commit()
    assert (await client.get("/v1/quote", headers=bearer(key["key"]))).status_code == 401


async def test_an_expired_key_is_refused_but_one_still_in_grace_works(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    org = await make_org(client)
    old = await make_key(client, org["id"])
    async with db() as session:
        await session.execute(
            update(ApiKey).values(expires_at=datetime.now(UTC) + timedelta(hours=1))
        )
        await session.commit()
    assert (await client.get("/v1/quote", headers=bearer(old["key"]))).status_code == 200
    async with db() as session:
        await session.execute(
            update(ApiKey).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()
    assert (await client.get("/v1/quote", headers=bearer(old["key"]))).status_code == 401


async def test_expired_keys_do_not_count_toward_the_three_key_limit(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    org = await make_org(client)
    for _ in range(3):
        await make_key(client, org["id"])
    async with db() as session:
        await session.execute(
            update(ApiKey).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()
    await make_key(client, org["id"])  # allowed: the old three are dead
