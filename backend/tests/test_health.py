import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from adify_api.core.config import Settings
from adify_api.main import create_app

WEB_ORIGIN = "https://web.example.test"
API_ORIGIN = "https://api.example.test"
PRODUCTION = {
    "environment": "production",
    "web_base_url": WEB_ORIGIN,
    "api_public_url": API_ORIGIN,
    "cors_origins": [WEB_ORIGIN],
    "mono_api_url": "https://mono.example.test",
    "jwt_secret": "a-synthetic-deployment-secret-for-tests",
}


def test_liveness_and_openapi_contract():
    asyncio.run(check_contract())


async def check_contract():
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

        schema = (await client.get("/openapi.json")).json()
        assert "/api/v1/health" in schema["paths"]
        assert schema["info"]["title"] == "Adify API"


@pytest.mark.parametrize(
    ("overrides", "setting"),
    [
        ({"web_base_url": "http://web.example.test"}, "ADIFY_WEB_BASE_URL"),
        ({"api_public_url": ""}, "ADIFY_API_PUBLIC_URL"),
        ({"api_public_url": "http://api.example.test"}, "ADIFY_API_PUBLIC_URL"),
        ({"api_public_url": "https://*.example.test"}, "ADIFY_API_PUBLIC_URL"),
        ({"cors_origins": ["*"]}, "ADIFY_CORS_ORIGINS"),
        ({"cors_origins": ["https://other.example.test"]}, "ADIFY_CORS_ORIGINS"),
        ({"mono_api_url": "http://mono-mock:8000"}, "ADIFY_MONO_API_URL"),
        ({"jwt_secret": ""}, "ADIFY_JWT_SECRET"),
    ],
)
def test_production_rejects_unsafe_transport_settings(overrides, setting):
    with pytest.raises(ValidationError, match=setting):
        Settings(**(PRODUCTION | overrides))


@pytest.mark.anyio
async def test_production_redirect_and_cors_use_only_trusted_proxy_headers(monkeypatch):
    settings = Settings(**PRODUCTION, refresh_cookie_secure=False)
    assert settings.refresh_cookie_secure
    monkeypatch.setattr("adify_api.main.get_settings", lambda: settings)
    proxy = "192.0.2.10"
    app = ProxyHeadersMiddleware(create_app(), trusted_hosts=proxy)
    untrusted = ASGITransport(app=app, client=("192.0.2.20", 1234))
    async with AsyncClient(transport=untrusted, base_url=API_ORIGIN) as client:
        redirect = await client.post(
            "http://api.example.test/api/v1/health?probe=1",
            headers={"X-Forwarded-Proto": "https"},
        )
        assert redirect.status_code == 307
        assert redirect.headers["location"] == f"{API_ORIGIN}/api/v1/health?probe=1"
        assert (await client.get("http://other.example.test/api/v1/health")).status_code == 400

    trusted = ASGITransport(app=app, client=(proxy, 1234))
    async with AsyncClient(transport=trusted, base_url="http://api.example.test") as client:
        forwarded = {"X-Forwarded-Proto": "https"}
        assert (await client.get("/api/v1/health", headers=forwarded)).status_code == 200
        for origin, code in ((WEB_ORIGIN, 200), ("http://web.example.test", 400)):
            preflight = await client.options(
                "/api/v1/auth/refresh",
                headers=forwarded | {"Origin": origin, "Access-Control-Request-Method": "POST"},
            )
            assert preflight.status_code == code
            assert preflight.headers.get("access-control-allow-origin") == (
                WEB_ORIGIN if code == 200 else None
            )
            if code == 200:
                assert preflight.headers["access-control-allow-credentials"] == "true"
