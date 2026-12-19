# FLOW360 Enterprise Mining Intelligence

FLOW360 is the existing Interworld mining-intelligence product workspace. This repository is a development-stage source tree; a successful page load or API response is not proof of a connected mine, tenant, telemetry stream, risk model, ESG feed, or production deployment.

## Current source boundaries

- The frontend directory contains the React command-centre interface.
- The backend directory contains the FastAPI application and product API contracts.
- Sovereign identity remains outside this product. Protected API requests require a trusted server-side verifier adapter for the existing Interworld Core principal. FLOW360 does not issue JWTs, create credentials, or maintain a second identity store.
- Each protected request is checked for a FLOW360 product scope and an explicit permission. Tenant data adapters receive the verified tenant and subject; returned records are checked against that tenant.
- The default application has no Core verifier or live domain adapters. Protected routes therefore return a clear 503 not_configured response instead of exposing sample tenant records or generating random risk, ESG, simulation, or telemetry values.
- CORS is deny-by-default. If a separately hosted console is approved, configure exact origins in FLOW360_CORS_ALLOWED_ORIGINS; wildcard origins are rejected. Prefer same-origin deployment.

## Local development

Backend:

    cd backend
    python -m pip install -r requirements-dev.txt
    python -m uvicorn main:app --host 127.0.0.1 --port 8000
    python -m pytest -q tests

Frontend:

    cd frontend
    npm install
    npm start

The development server proxies API calls to 127.0.0.1:8000. For a controlled deployment, set REACT_APP_API_BASE_URL only when an approved API origin is required; otherwise use a same-origin reverse proxy.

## Operational gate

The application is not operational until all of the following are independently verified: Core principal verification and revocation; tenant/object-level authorisation; real tenant-owned asset inventory; a validated risk engine; a real simulation adapter; a verified ESG data source; authenticated tenant-scoped telemetry; deployment and TLS controls; monitoring; and backup/recovery. The root endpoint reports configuration state only, not operational health.

No production deployment, external outreach, customer data import, payment action, or live mine-system connection is enabled by this repository change.
