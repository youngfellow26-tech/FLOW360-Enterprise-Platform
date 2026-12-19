"""Fail-closed adapter contract for the existing Interworld Core identity authority.

This module deliberately does not issue tokens, verify browser-supplied claims, or
create a second identity store. A deployment must inject a trusted server-side
Core principal verifier during application composition.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException, Request, WebSocket


@dataclass(frozen=True)
class CorePrincipal:
    subject_id: str
    tenant_id: str
    product_scopes: frozenset[str]
    permissions: frozenset[str]

    def __post_init__(self) -> None:
        if not self.subject_id.strip() or not self.tenant_id.strip():
            raise ValueError("Core principal requires a subject and tenant")


class CorePrincipalVerifier(Protocol):
    async def verify_http(self, request: Request) -> CorePrincipal | None:
        """Validate the existing Core session and resolve its trusted principal."""

    async def verify_websocket(self, websocket: WebSocket) -> CorePrincipal | None:
        """Validate the existing Core session for a WebSocket handshake."""


async def require_core_principal(request: Request) -> CorePrincipal:
    verifier: CorePrincipalVerifier | None = getattr(
        request.app.state, "core_principal_verifier", None
    )
    if verifier is None:
        raise HTTPException(status_code=503, detail="core_identity_not_configured")

    try:
        principal = await verifier.verify_http(request)
    except Exception:
        raise HTTPException(status_code=503, detail="core_identity_verification_unavailable") from None
    if not isinstance(principal, CorePrincipal):
        raise HTTPException(status_code=401, detail="unauthorized")
    return principal


def require_permission(permission: str):
    async def dependency(request: Request) -> CorePrincipal:
        principal = await require_core_principal(request)
        if permission not in principal.permissions:
            raise HTTPException(status_code=403, detail="permission_denied")
        if "FLOW360" not in principal.product_scopes:
            raise HTTPException(status_code=403, detail="product_scope_denied")
        return principal

    return dependency


async def verify_websocket_principal(websocket: WebSocket) -> CorePrincipal | None:
    verifier: CorePrincipalVerifier | None = getattr(
        websocket.app.state, "core_principal_verifier", None
    )
    if verifier is None:
        await websocket.close(code=1013, reason="Core identity is not configured")
        return None

    try:
        principal = await verifier.verify_websocket(websocket)
    except Exception:
        await websocket.close(code=1011, reason="Identity verification failed")
        return None
    if not isinstance(principal, CorePrincipal):
        await websocket.close(code=1008, reason="Unauthorised")
        return None
    if (
        "flow360:telemetry:read" not in principal.permissions
        or "FLOW360" not in principal.product_scopes
    ):
        await websocket.close(code=1008, reason="Permission denied")
        return None
    return principal
