# API-key gateway

Work in progress. See DESIGN.md for the design and the reasons behind it.

## Run

    cp .env.example .env     # then edit the two secrets
    docker compose up --build

The gateway is served on http://localhost:8080 through nginx, with 3 API instances.

## Try it

    ADMIN="X-Admin-Token: <your ADMIN_TOKEN>"

    # 1. create an organization on the "free" plan
    curl -XPOST localhost:8080/admin/orgs -H "$ADMIN" \
         -H 'content-type: application/json' -d '{"name":"acme","plan":"free"}'

    # 2. create a key for it (the full key is shown ONCE, copy it)
    curl -XPOST localhost:8080/admin/orgs/<org id>/keys -H "$ADMIN"

    # 3. call the protected API
    curl localhost:8080/v1/quote -H "Authorization: Bearer <key>"

## Endpoints (so far)

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /v1/quote` | API key (`Authorization: Bearer`) | The protected quotes API |
| `POST /admin/plans` | admin token | Create a plan |
| `POST /admin/orgs` | admin token | Create an organization on a plan |
| `PATCH /admin/orgs/{id}/plan` | admin token | Change an organization's plan |
| `POST /admin/orgs/{id}/keys` | admin token | Create a key (max 3 usable per organization) |
| `GET /healthz`, `GET /readyz` | none | Liveness / readiness |

Errors are JSON: `{"error": {"code": "...", "message": "..."}}`.

## Develop

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    # tests need Postgres and Redis, e.g. `docker compose up -d postgres redis`
    export KEY_PEPPER=... ADMIN_TOKEN=...   # any 16+ character values
    ruff check . && ruff format --check . && mypy && pytest
