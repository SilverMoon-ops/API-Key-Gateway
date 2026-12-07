from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


async def test_healthz_reports_ok_and_instance() -> None:
    settings = Settings(key_pepper="p" * 16, admin_token="a" * 16, instance_id="test-1")
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "instance": "test-1"}
