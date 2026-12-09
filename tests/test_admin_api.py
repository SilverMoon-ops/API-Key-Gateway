import asyncio

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import ApiKey
from tests.conftest import ADMIN_HEADERS
from tests.helpers import make_key, make_org


async def test_admin_endpoints_need_the_admin_token(client: AsyncClient) -> None:
    org = await make_org(client)
    calls = [
        client.post(
            "/admin/plans", json={"name": "x", "rate_per_sec": 1, "burst": 1, "monthly_quota": 1}
        ),
        client.post("/admin/orgs", json={"name": "x", "plan": "free"}),
        client.patch(f"/admin/orgs/{org['id']}/plan", json={"plan": "pro"}),
        client.post(f"/admin/orgs/{org['id']}/keys"),
    ]
    for response in await asyncio.gather(*calls):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_admin_token"


async def test_wrong_admin_token_is_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/admin/orgs", json={"name": "x", "plan": "free"}, headers={"X-Admin-Token": "nope"}
    )
    assert response.status_code == 401


async def test_create_org_and_plan(client: AsyncClient) -> None:
    response = await client.post(
        "/admin/plans",
        json={"name": "gold", "rate_per_sec": 200, "burst": 400, "monthly_quota": 5_000_000},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 201
    org = await make_org(client, "big-co", "gold")
    assert org["plan"] == "gold"


async def test_duplicate_names_conflict(client: AsyncClient) -> None:
    await make_org(client, "acme")
    again = await client.post(
        "/admin/orgs", json={"name": "acme", "plan": "free"}, headers=ADMIN_HEADERS
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "org_name_taken"
    plan = await client.post(
        "/admin/plans",
        json={"name": "free", "rate_per_sec": 1, "burst": 1, "monthly_quota": 1},
        headers=ADMIN_HEADERS,
    )
    assert plan.status_code == 409


async def test_unknown_plan_is_a_clear_404(client: AsyncClient) -> None:
    response = await client.post(
        "/admin/orgs", json={"name": "x", "plan": "platinum"}, headers=ADMIN_HEADERS
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "plan_not_found"


async def test_change_plan(client: AsyncClient) -> None:
    org = await make_org(client, plan="free")
    response = await client.patch(
        f"/admin/orgs/{org['id']}/plan", json={"plan": "pro"}, headers=ADMIN_HEADERS
    )
    assert response.status_code == 200
    assert response.json()["plan"] == "pro"
    missing = await client.patch(
        "/admin/orgs/00000000-0000-0000-0000-000000000000/plan",
        json={"plan": "pro"},
        headers=ADMIN_HEADERS,
    )
    assert missing.status_code == 404


async def test_create_key_for_unknown_org_is_404(client: AsyncClient) -> None:
    response = await client.post(
        "/admin/orgs/00000000-0000-0000-0000-000000000000/keys", headers=ADMIN_HEADERS
    )
    assert response.status_code == 404


async def test_an_org_can_have_three_usable_keys_not_four(client: AsyncClient) -> None:
    org = await make_org(client)
    for _ in range(3):
        await make_key(client, org["id"])
    fourth = await client.post(f"/admin/orgs/{org['id']}/keys", headers=ADMIN_HEADERS)
    assert fourth.status_code == 409
    assert fourth.json()["error"]["code"] == "key_limit_reached"


async def test_key_limit_holds_under_concurrent_requests(
    client: AsyncClient, db: async_sessionmaker[AsyncSession]
) -> None:
    """10 simultaneous 'create key' calls: exactly 3 may win. This only passes
    because the organization row is locked while counting."""
    org = await make_org(client)
    responses = await asyncio.gather(
        *[client.post(f"/admin/orgs/{org['id']}/keys", headers=ADMIN_HEADERS) for _ in range(10)]
    )
    assert sorted(r.status_code for r in responses) == [201] * 3 + [409] * 7
    async with db() as session:
        stored = (await session.execute(select(ApiKey))).scalars().all()
    assert len(stored) == 3
