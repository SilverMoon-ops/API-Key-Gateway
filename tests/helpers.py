from typing import Any

from httpx import AsyncClient

from tests.conftest import ADMIN_HEADERS


async def make_org(client: AsyncClient, name: str = "acme", plan: str = "free") -> dict[str, Any]:
    response = await client.post(
        "/admin/orgs", json={"name": name, "plan": plan}, headers=ADMIN_HEADERS
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def make_key(client: AsyncClient, org_id: str) -> dict[str, Any]:
    response = await client.post(f"/admin/orgs/{org_id}/keys", headers=ADMIN_HEADERS)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}
