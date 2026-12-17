# Component and Deployment View

**Phase:** 2, Architecture Design
**Status:** Approved 2026-12-13 (Phase 2)
**Related:** [architecture.md](architecture.md), [threat-model.md](threat-model.md), [decisions.md](decisions.md) ADR-005, ADR-013, ADR-021, ADR-024

The system ships as five container images: web, api, worker, agents and ml. They run unchanged on a laptop (Docker Compose) and in the cloud. Only the API and worker containers can reach the database. No cloud resources are created until the owner answers Q-05.

## 1. Component diagram

```mermaid
flowchart TB
    subgraph Client["Browser"]
        UI["Portals EN/AR<br/>student / instructor / admin"]
    end

    subgraph webc["web container (Next.js)"]
        SSR["Server components + BFF route handlers"]
        GEN["Generated API client"]
    end

    subgraph apic["api container (FastAPI)"]
        ROUTERS["Routers /api/v1"]
        AUTHZ["Auth + RBAC + ownership"]
        MODULES["13 domain modules"]
        OUTBOXW["Outbox writer"]
    end

    subgraph workerc["worker container"]
        JOBS["Outbox consumers: notifications, waitlist,<br/>file scan, GPA cache, ML staleness"]
        SCHED["Fixed schedule: nightly scoring 02:00,<br/>partitions, cleanup, snapshots, retention"]
    end

    subgraph agentc["agents container"]
        MGR["Manager + 4 role agents"]
        GW["LLM gateway (mock by default)"]
        MCP["MCP servers (stdio sidecars)"]
    end

    subgraph mlc["ml container"]
        TRAIN["Training + evaluation (batch)"]
        SCORE["Scoring + what-if endpoint"]
    end

    DB[("PostgreSQL 16 + pgvector")]
    OBJ[("Object storage (S3 API)")]
    MLF[("MLflow artifacts")]
    AV["ClamAV"]
    LLM["LLM provider (external)"]

    UI --> SSR
    SSR --> GEN --> ROUTERS
    UI -. chat over SSE .-> MGR
    ROUTERS --> AUTHZ --> MODULES --> DB
    MODULES --> OBJ
    MODULES --> OUTBOXW --> DB
    JOBS --> DB
    JOBS --> AV
    JOBS -. waitlist promotion .-> ROUTERS
    SCHED --> DB
    MGR --> MCP --> ROUTERS
    MGR --> GW --> LLM
    SCORE --> ROUTERS
    TRAIN --> MLF
    SCORE --> MLF
```

## 2. Containers

| Container | Image contents | Scales | Talks to | Never talks to |
| --- | --- | --- | --- | --- |
| `web` | Next.js standalone build | Horizontally (stateless) | `api`, `agents` | Database, storage |
| `api` | FastAPI app (uvicorn) | Horizontally (stateless) | PostgreSQL, object storage, `ml` (what-if only) | LLM provider |
| `worker` | Same codebase as `api`, worker entrypoint | 1–N (outbox claims use `SKIP LOCKED`; scheduled tasks run on one instance, guarded by a PostgreSQL advisory lock) | PostgreSQL (`app_worker`), object storage, ClamAV, `api` (internal waitlist promotion only) | LLM provider |
| `agents` | Agent service + MCP servers | Horizontally (stateless) | `api`, LLM provider (through the gateway) | Database, storage |
| `ml` | Scoring service + training CLI | 1 (batch) | `api` (ML credential), MLflow store | Database |
| `clamav` | Official ClamAV image | 1 | n/a | n/a |

## 3. Local development (Docker Compose)

Started with `make up` in Phase 5:

| Service | Purpose | Port |
| --- | --- | --- |
| `postgres` | PostgreSQL 16 with pgvector | 5432 |
| `minio` | S3-compatible storage | 9000 / 9001 console |
| `clamav` | Upload scanning | internal |
| `api` | Core API with auto-reload | 8000 |
| `worker` | Outbox consumers and fixed schedule | n/a |
| `web` | Next.js dev server | 3000 |
| `agents` | Agent service, `LLM_PROVIDER=mock` | 8100 |
| `ml` | ML service | 8200 |
| `mlflow` | Local tracking UI (file store) | 5000 |
| `mock-api` | Prism mock server generated from `contracts/openapi.yaml`, for frontend work | 4010 |

Database commands (Phase 3):

| Command | Does |
| --- | --- |
| `make db-up` | Start PostgreSQL 16 + pgvector and wait until it is healthy |
| `make migrate` | Upgrade the development database to head as `app_migrator` |
| `make seed` | Load reference data (roles, permissions, settings); idempotent. The synthetic university is added in Phase 3 PR 10. |
| `make db-test` | Run the backend tests against the separate `<database>_test` database |
| `make db-reset` | Delete the local volume and re-run the bootstrap (needed once after the bootstrap changes) |
| `make db-down` | Stop the database |

**Bootstrap.** On first start the container runs `infra/db/init/001-create-roles.sh` as the superuser: it creates the four roles, the development and test databases, and installs `vector` (pgvector is not a trusted extension in PostgreSQL 16, so a non-superuser migration cannot create it). A managed cloud database needs the same one-time step, run by the provider's admin user, before the first migration.

Everything is free and local. No API keys are needed.

## 4. Cloud deployment (MVP target, provider to be chosen in Q-05)

```mermaid
flowchart LR
    U["Users"] --> CDN["TLS load balancer<br/>+ WAF rules"]
    subgraph Public["Public subnet"]
        CDN
    end
    subgraph Private["Private app subnet"]
        WEB["web x2"]
        API["api x2"]
        WRK["worker x1"]
        AGT["agents x1 (disabled until budget approved)"]
        MLS["ml x1"]
    end
    subgraph DataNet["Private data subnet"]
        PG[("Managed PostgreSQL<br/>backups + PITR")]
    end
    S3[("Managed object storage<br/>encrypted, private")]
    SM["Secret manager"]
    OBS["Logs, metrics, traces"]

    CDN --> WEB
    WEB --> API
    WEB --> AGT
    AGT --> API
    MLS --> API
    API --> PG
    WRK --> PG
    API --> S3
    WRK --> S3
    API -.-> SM
    AGT -.-> SM
    API -.-> OBS
    AGT -.-> OBS
```

**Requirements for any chosen provider:**
- a managed container service;
- managed PostgreSQL 16 with pgvector, automated backups and point-in-time recovery;
- S3-compatible object storage;
- a secret manager;
- private networking;
- TLS certificates.

No provider-specific SDKs are allowed in application code (ADR-013).

**Initial sizing** for 1,000 students and 100 concurrent users:
- 2 small instances each of `web` and `api`;
- 1 each of `worker`, `agents` and `ml`;
- a small managed database (2 vCPU, 4–8 GB).

These are estimates to be confirmed by the Phase 9 load test, and costs are quoted to the owner before anything is created.

## 5. Network and access rules

| From → to | Allowed | Credential |
| --- | --- | --- |
| Internet → load balancer | 443 only | n/a |
| Load balancer → web | 3000 | n/a |
| web → api | 8000 | User session cookies |
| web → agents | 8100 | Delegated token (per chat) |
| agents → api | 8000 | Delegated token |
| agents → LLM provider | 443 egress allowlist | Provider key from secret manager |
| ml → api | 8000 | ML service credential |
| worker → api | 8000 | Worker service credential, scope `waitlist:promote` only (ADR-024) |
| api, worker → PostgreSQL | 5432 | Separate least-privilege DB roles: `app_api`, `app_worker`, `app_migrator`, optional `app_readonly` (ADR-024) |
| Anything else → PostgreSQL | Denied | n/a |

## 6. Configuration

All configuration comes from environment variables. `.env.example` documents them; real values come from the secret manager.

| Variable (examples) | Used by | Default |
| --- | --- | --- |
| `DATABASE_URL` | api (`app_api`) | local compose DB |
| `WORKER_DATABASE_URL` | worker (`app_worker`) | local compose DB |
| `MIGRATOR_DATABASE_URL` | migration and seed job (`app_migrator`) | local compose DB |
| `READONLY_DATABASE_URL` | developer inspection (`app_readonly`, optional) | local compose DB |
| `TEST_DATABASE_NAME` | database tests | `<database>_test`; must end in `_test` |
| `POSTGRES_PASSWORD`, `APP_MIGRATOR_PASSWORD`, `APP_API_PASSWORD`, `APP_WORKER_PASSWORD`, `APP_READONLY_PASSWORD`, `POSTGRES_PORT` | local `postgres` container bootstrap only | placeholders in `.env.example` |
| `JWT_SIGNING_KEYS` | api | generated in dev |
| `S3_ENDPOINT`, `S3_BUCKET` | api, worker | MinIO |
| `UNIVERSITY_TIMEZONE` | api, worker, web | `Asia/Beirut` |
| `DEFAULT_LOCALE` | web | `en` |
| `LLM_PROVIDER` | agents | `mock` |
| `LLM_MONTHLY_CAP_USD` | agents | `0` (real calls disabled) |
| `AI_ENABLED` | api, web | `false` |
| `ML_SERVICE_TOKEN` | ml, api | generated in dev |
| `WORKER_SERVICE_TOKEN` | worker, api | generated in dev |

## 7. Health, backups and operations

- **Health endpoints:** `/healthz` (process up) and `/readyz` (dependencies reachable) on every service.
- **Backups:** daily automated database backups with point-in-time recovery; object storage versioning on. A restore drill each semester (NFR-05).
- **Migrations:** run as a one-off job with the `app_migrator` role before the new `api` version starts. Every migration must be backward compatible with the previous release (expand, then contract).
- **Deploys:** rolling. The previous image is kept for one-click rollback.
- **Degraded modes:**
  - If `agents` is down, the assistant panel shows "unavailable".
  - If `ml` is down, the last predictions stay.
  - If ClamAV is down, uploads queue as `scan_pending` and are not downloadable until scanned.
