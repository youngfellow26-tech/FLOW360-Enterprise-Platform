from __future__ import annotations

import os
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

try:
    from .security import CorePrincipal, CorePrincipalVerifier, require_permission, verify_websocket_principal
except ImportError:  # Supports the documented cd backend && uvicorn main:app entrypoint.
    from security import CorePrincipal, CorePrincipalVerifier, require_permission, verify_websocket_principal


class Scenario(BaseModel):
    event: str = Field(min_length=1, max_length=200)
    fuel_change: float = Field(ge=-100, le=100)
    logistics_delay: int = Field(ge=0, le=365)


def _configured_origins() -> list[str]:
    raw = os.getenv("FLOW360_CORS_ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    if "*" in origins:
        raise RuntimeError("wildcard CORS origins are forbidden")
    return origins


def create_app(
    *,
    core_principal_verifier: CorePrincipalVerifier | None = None,
    tenant_directory: Any | None = None,
    risk_engine: Any | None = None,
    simulation_engine: Any | None = None,
    esg_source: Any | None = None,
    telemetry_source: Any | None = None,
    allowed_origins: list[str] | None = None,
) -> FastAPI:
    origins = _configured_origins() if allowed_origins is None else allowed_origins
    if "*" in origins:
        raise RuntimeError("wildcard CORS origins are forbidden")

    app = FastAPI(title="FLOW360 Enterprise Intelligence")
    app.state.core_principal_verifier = core_principal_verifier
    app.state.tenant_directory = tenant_directory
    app.state.risk_engine = risk_engine
    app.state.simulation_engine = simulation_engine
    app.state.esg_source = esg_source
    app.state.telemetry_source = telemetry_source

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )

    @app.get("/")
    async def root():
        configured = {
            "identity": app.state.core_principal_verifier is not None,
            "tenant_directory": app.state.tenant_directory is not None,
            "risk_engine": app.state.risk_engine is not None,
            "simulation_engine": app.state.simulation_engine is not None,
            "esg_source": app.state.esg_source is not None,
            "telemetry_source": app.state.telemetry_source is not None,
        }
        return {
            "platform": "FLOW360 Enterprise",
            "status": "configuration_complete" if all(configured.values()) else "degraded",
            "capabilities": {
                key: "configured" if value else "not_configured"
                for key, value in configured.items()
            },
        }

    @app.get("/tenants")
    async def get_tenants(
        principal: CorePrincipal = Depends(require_permission("flow360:tenant:list")),
    ):
        directory = app.state.tenant_directory
        if directory is None:
            raise HTTPException(status_code=503, detail="tenant_directory_not_configured")
        records = await directory.list_for_tenant(
            tenant_id=principal.tenant_id,
            actor_subject_id=principal.subject_id,
        )
        if not isinstance(records, list) or any(
            not isinstance(record, dict) or record.get("tenant_id") != principal.tenant_id
            for record in records
        ):
            raise HTTPException(status_code=502, detail="tenant_scope_contract_violation")
        return records

    @app.get("/ai/risk/{asset}")
    async def risk(
        asset: str,
        principal: CorePrincipal = Depends(require_permission("flow360:risk:read")),
    ):
        engine = app.state.risk_engine
        if engine is None:
            raise HTTPException(status_code=503, detail="risk_engine_not_configured")
        result = await engine.forecast(
            tenant_id=principal.tenant_id,
            actor_subject_id=principal.subject_id,
            asset_id=asset,
        )
        if (
            not isinstance(result, dict)
            or result.get("tenant_id") != principal.tenant_id
            or result.get("asset_id") != asset
        ):
            raise HTTPException(status_code=502, detail="tenant_scope_contract_violation")
        return result

    @app.post("/simulate")
    async def simulate(
        scenario: Scenario,
        principal: CorePrincipal = Depends(require_permission("flow360:simulation:run")),
    ):
        engine = app.state.simulation_engine
        if engine is None:
            raise HTTPException(status_code=503, detail="simulation_engine_not_configured")
        result = await engine.simulate(
            tenant_id=principal.tenant_id,
            actor_subject_id=principal.subject_id,
            scenario=scenario.model_dump(),
        )
        if not isinstance(result, dict) or result.get("tenant_id") != principal.tenant_id:
            raise HTTPException(status_code=502, detail="tenant_scope_contract_violation")
        return result

    @app.get("/esg")
    async def esg(
        principal: CorePrincipal = Depends(require_permission("flow360:esg:read")),
    ):
        source = app.state.esg_source
        if source is None:
            raise HTTPException(status_code=503, detail="esg_source_not_configured")
        result = await source.metrics_for_tenant(
            tenant_id=principal.tenant_id,
            actor_subject_id=principal.subject_id,
        )
        if not isinstance(result, dict) or result.get("tenant_id") != principal.tenant_id:
            raise HTTPException(status_code=502, detail="tenant_scope_contract_violation")
        return result

    @app.websocket("/telemetry")
    async def telemetry(websocket: WebSocket):
        principal = await verify_websocket_principal(websocket)
        if principal is None:
            return
        source = app.state.telemetry_source
        if source is None:
            await websocket.close(code=1013, reason="Telemetry source is not configured")
            return
        await websocket.accept()
        async for event in source.stream(
            tenant_id=principal.tenant_id,
            actor_subject_id=principal.subject_id,
        ):
            if not isinstance(event, dict) or event.get("tenant_id") != principal.tenant_id:
                await websocket.close(code=1011, reason="Telemetry tenant scope violation")
                return
            await websocket.send_json(event)

    return app


app = create_app()
