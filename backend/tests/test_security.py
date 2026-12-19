import asyncio

import httpx

from main import create_app
from security import CorePrincipal


class Verifier:
    async def verify_http(self, request):
        return CorePrincipal(
            subject_id="subject-1",
            tenant_id="tenant-1",
            product_scopes=frozenset({"FLOW360"}),
            permissions=frozenset({"flow360:tenant:list"}),
        )

    async def verify_websocket(self, websocket):
        return CorePrincipal(
            subject_id="subject-1",
            tenant_id="tenant-1",
            product_scopes=frozenset({"FLOW360"}),
            permissions=frozenset({"flow360:telemetry:read"}),
        )


class TenantDirectory:
    async def list_for_tenant(self, *, tenant_id, actor_subject_id):
        assert tenant_id == "tenant-1"
        assert actor_subject_id == "subject-1"
        return [{"tenant_id": tenant_id, "label": "Authorised tenant"}]


def request(app, method, path, **kwargs):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(run())


def test_health_does_not_claim_operational_when_dependencies_are_missing():
    response = request(create_app(), "GET", "/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["capabilities"]["identity"] == "not_configured"
    assert body["capabilities"]["tenant_directory"] == "not_configured"


def test_protected_routes_fail_closed_without_core_identity():
    app = create_app()
    for path in ("/tenants", "/ai/risk/haul-truck-21", "/esg"):
        response = request(app, "GET", path)
        assert response.status_code == 503
        assert response.json()["detail"] == "core_identity_not_configured"

    response = request(
        app,
        "POST",
        "/simulate",
        json={"event": "weather", "fuel_change": 2, "logistics_delay": 1},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "core_identity_not_configured"


def test_tenant_data_is_scoped_to_the_verified_core_principal():
    app = create_app(
        core_principal_verifier=Verifier(),
        tenant_directory=TenantDirectory(),
    )
    response = request(app, "GET", "/tenants")
    assert response.status_code == 200
    assert response.json() == [{"tenant_id": "tenant-1", "label": "Authorised tenant"}]


def test_missing_permission_is_denied():
    class ReadOnlyVerifier:
        async def verify_http(self, request):
            return CorePrincipal(
                subject_id="subject-1",
                tenant_id="tenant-1",
                product_scopes=frozenset({"FLOW360"}),
                permissions=frozenset(),
            )

        async def verify_websocket(self, websocket):
            return None

    app = create_app(
        core_principal_verifier=ReadOnlyVerifier(),
        tenant_directory=TenantDirectory(),
    )
    response = request(app, "GET", "/tenants")
    assert response.status_code == 403
    assert response.json()["detail"] == "permission_denied"


def test_wrong_product_scope_is_denied():
    class WrongProductVerifier:
        async def verify_http(self, request):
            return CorePrincipal(
                subject_id="subject-1",
                tenant_id="tenant-1",
                product_scopes=frozenset({"SKOON"}),
                permissions=frozenset({"flow360:tenant:list"}),
            )

        async def verify_websocket(self, websocket):
            return None

    app = create_app(
        core_principal_verifier=WrongProductVerifier(),
        tenant_directory=TenantDirectory(),
    )
    response = request(app, "GET", "/tenants")
    assert response.status_code == 403
    assert response.json()["detail"] == "product_scope_denied"


def test_wildcard_cors_is_not_enabled_by_default():
    app = create_app()
    response = request(
        app,
        "OPTIONS",
        "/tenants",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in response.headers


def test_wildcard_cors_configuration_is_rejected():
    try:
        create_app(allowed_origins=["*"])
    except RuntimeError as exc:
        assert "wildcard CORS" in str(exc)
    else:
        raise AssertionError("wildcard CORS must not be accepted")


def test_configured_origin_is_allowed_without_credentialed_cors():
    app = create_app(allowed_origins=["https://console.example"])
    response = request(
        app,
        "OPTIONS",
        "/tenants",
        headers={
            "Origin": "https://console.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers["access-control-allow-origin"] == "https://console.example"
    assert response.headers.get("access-control-allow-credentials") != "true"


def test_simulation_requires_identity_before_any_execution():
    app = create_app()
    response = request(
        app,
        "POST",
        "/simulate",
        json={"event": "weather", "fuel_change": 2, "logistics_delay": 1},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "core_identity_not_configured"


def test_scenario_numeric_inputs_are_bounded():
    class SimulationVerifier:
        async def verify_http(self, request):
            return CorePrincipal(
                subject_id="subject-1",
                tenant_id="tenant-1",
                product_scopes=frozenset({"FLOW360"}),
                permissions=frozenset({"flow360:simulation:run"}),
            )

        async def verify_websocket(self, websocket):
            return None

    app = create_app(core_principal_verifier=SimulationVerifier())
    response = request(
        app,
        "POST",
        "/simulate",
        json={"event": "weather", "fuel_change": 1000, "logistics_delay": 1},
    )
    assert response.status_code == 422


def test_tenant_directory_cannot_return_another_tenant():
    class LeakingDirectory:
        async def list_for_tenant(self, *, tenant_id, actor_subject_id):
            return [{"tenant_id": "tenant-2", "label": "Other tenant"}]

    app = create_app(
        core_principal_verifier=Verifier(),
        tenant_directory=LeakingDirectory(),
    )
    response = request(app, "GET", "/tenants")
    assert response.status_code == 502
    assert response.json()["detail"] == "tenant_scope_contract_violation"


def test_configured_identity_without_risk_engine_does_not_return_fake_risk():
    class RiskVerifier:
        async def verify_http(self, request):
            return CorePrincipal(
                subject_id="subject-1",
                tenant_id="tenant-1",
                product_scopes=frozenset({"FLOW360"}),
                permissions=frozenset({"flow360:risk:read"}),
            )

        async def verify_websocket(self, websocket):
            return None

    app = create_app(core_principal_verifier=RiskVerifier())
    response = request(app, "GET", "/ai/risk/haul-truck-21")
    assert response.status_code == 503
    assert response.json()["detail"] == "risk_engine_not_configured"
