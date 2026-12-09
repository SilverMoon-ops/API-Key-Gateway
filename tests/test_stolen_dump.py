"""Guarantee 2: a stolen database dump reveals no usable keys.

We play the attacker. "Dump" = every value in every table, in every encoding
we can think of. Then we try to use all of it against the live API.
"""

import base64
from collections.abc import Iterable
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Base
from tests.conftest import PEPPER
from tests.helpers import bearer, make_key, make_org

HEX = "0123456789abcdef"


async def dump_everything(db: async_sessionmaker[AsyncSession]) -> list[Any]:
    values: list[Any] = []
    async with db() as session:
        for table in Base.metadata.sorted_tables:
            rows = (await session.execute(select(table))).all()
            for row in rows:
                values.extend(row)
    return values


def encodings(value: Any) -> Iterable[str]:
    """Every textual form an attacker might try or search for."""
    if isinstance(value, bytes | memoryview):
        raw = bytes(value)
        yield raw.hex()
        yield base64.b64encode(raw).decode()
        yield base64.urlsafe_b64encode(raw).decode()
        yield raw.decode("latin-1")
    else:
        yield str(value)


async def test_dump_contains_no_key_secret_or_pepper(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    org = await make_org(client)
    keys = [await make_key(client, org["id"]) for _ in range(3)]
    blob = "\n".join(e for v in await dump_everything(db) for e in encodings(v))

    for key in keys:
        secret = key["key"].split("_")[2]
        assert key["key"] not in blob, "full key is in the database"
        assert secret not in blob, "key secret is in the database"
    assert PEPPER not in blob, "the pepper is in the database"


async def test_everything_in_the_dump_is_useless_as_a_credential(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    org = await make_org(client)
    victim = await make_key(client, org["id"])
    candidates = {e for v in await dump_everything(db) for e in encodings(v)}
    assert len(candidates) > 10  # the attacker really has data to try

    prefixes = {victim["prefix"]}
    attempts: set[str] = set()
    for value in candidates:
        if not (value.isascii() and value.isprintable()):
            continue  # cannot even be sent in an HTTP header, so cannot be a key
        attempts.add(value)  # use the value as the whole key
        for prefix in prefixes:
            # The smart attack: the stored hash, dressed up as the secret.
            attempts.add(f"qk_{prefix}_{value}")
            attempts.add(f"qk_{prefix}_{value.lower()}")

    for attempt in attempts:
        response = await client.get("/v1/quote", headers=bearer(attempt))
        assert response.status_code == 401, f"dump value worked as a key: {attempt[:20]}..."

    # Sanity check: the attack harness is not just always failing.
    assert (await client.get("/v1/quote", headers=bearer(victim["key"]))).status_code == 200
