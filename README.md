# analytics_agent

Natural-language analytics agent that returns text, tables, charts, and file downloads. Built as a uv workspace with four packages deployed across three Docker images.

## Quick Start

```bash
cp .env.example .env    # fill in secrets (OpenAI key, auth secrets, LDAP/OTP)
uv sync                 # install all workspace packages
uv run qa               # interactive menu — start/stop services, run tests, tail logs
```

**Requirements:** Python ≥ 3.14, [uv](https://docs.astral.sh/uv/)

### Development services

```bash
uv run qa        # interactive menu (recommended)
uv run ui        # Chainlit UI — port 8001
uv run api       # FastAPI — port 8000
uv run worker    # Celery worker
uv run all       # start UI + API + Redis + LDAP together

uv run redis     # Redis server — port 6379
uv run chroma    # ChromaDB API server — port 8011
uv run ldap      # local LDAP dev server (macOS only, requires: brew install openldap)

uv run killports # kill processes on ports 8000 and 8001
```

`uv run qa` opens a terminal menu: E2E QA, Manual (toggle services), Tests, Logs.

### Production dependencies

| Dependency | Purpose |
|---|---|
| Python ≥ 3.14 | Runtime |
| Java (JRE) | OTP CLI JAR |
| LDAP server | Corporate LDAP for authentication |
| Redis | Celery broker + result backend |

## Architecture

```
Browser (Chainlit UI — :8001)
      │  session cookie (httpOnly JWT)
      ▼
  [API — :8000]
  ├─ POST /auth/ldap      LDAP credential check → pre_auth_token
  ├─ POST /auth/otp       OTP verify → session cookies
  ├─ POST /chat/stream    SSE streaming chat
  └─ POST /chart/action   edit / add / filter charts
      │
      ▼
  [Celery Worker — LangGraph Agent]
      │
      ▼
  history_loader → preflight_guardrail
       │ (interrupt) → history_saver → END
       ▼
  requirements_segmenter → planner → skill_router
       │
       ├─ report / files / export / viz agents
       └─ semantic_extractor → auth_check → sqldb / query / in_house_model
       │
       ▼
  synthesize_reviewer ─ retry → skill_router (max 3)
       │ (pass)          │ (exhausted)
       ▼                  ▼
  governance_pii_checker  fallback_agent
       │
       ▼
  history_saver → END
```

## Packages

| Package | Path | Key deps |
|---|---|---|
| `analytics-agent-core` | `packages/core/` | pydantic |
| `analytics-agent-ui` | `packages/ui/` | chainlit, httpx |
| `analytics-agent-api` | `packages/api/` | fastapi, uvicorn, ldap3 |
| `analytics-agent-worker` | `packages/worker/` | celery[redis], langgraph, langchain-openai |

All packages use `src/` layout: `packages/<name>/src/analytics_agent_<name>/`.

```
packages/
├── core/           # Shared contracts (framework-free) — Pydantic models, protocols, utilities
├── ui/             # Chainlit web app — SSE streaming, ChartJS custom element
├── api/            # FastAPI — auth (LDAP+OTP), chat proxy, chart actions
├── worker/         # LangGraph agent (17 nodes) + Celery task
└── ldap/           # Local OpenLDAP dev server (start/stop scripts + seed data)
```

Core defines protocols (`ChatService`, `ChartService`) that the worker implements. The API programs against core protocols, never worker internals. SSE event types and artifact dataclasses also live in core.

## Configuration

**Non-secret config** lives in `pyproject.toml` files under `[tool.analytics_agent.*]` sections. **Only secrets and environment-specific values** go in `.env`.

| Config file | What it configures |
|---|---|
| `packages/worker/pyproject.toml` | LLM models, Celery, Chainlit, prompts, logging |
| `packages/api/pyproject.toml` | Auth (TTL, session, JWT), LDAP, OTP, Redis, timeouts |
| `packages/ui/pyproject.toml` | Chainlit host/port, auth, Redis |
| `packages/core/pyproject.toml` | Ports, log path, security |

Env vars override toml values. `APP_ENV` switches behavioral profiles — `"dev"` uses mock LDAP/OTP and shorter timeouts; anything else uses production settings.

## Environment Variables

Only secrets and environment-specific overrides belong in `.env`. See `.env.example` for the full list.

| Variable | Required | Description |
|---|---|---|
| `OPENAI_API_KEY` | **yes** | OpenAI API key |
| `CHAINLIT_AUTH_SECRET` | **yes** | Session signing key |
| `HISTORY_API_KEY` | **yes** | Service-to-service auth key for `/history/*` endpoints |
| `APP_ENV` | no | `dev` (default) or `prod` — switches LDAP/OTP mock mode, timeouts, pre-auth TTL |
| `LOGIN_COOKIE_SECURE` | no | `false` for plain HTTP dev; `true` in prod |

LDAP and OTP secrets are also environment-specific — see `.env.example`.

## Auth Flow

1. `POST /auth/ldap` — ID + password → LDAP check → short-lived `pre_auth_token`
2. `POST /auth/otp` — OTP + token → OTP verify → sets `auth_token` + `auth_presence` cookies
3. Every page load: `auth_redirect.js` checks `auth_presence` cookie; redirects to `/login` if missing
4. `GET /auth/logout` — expires both cookies → redirect to `/login`

## Testing

```bash
uv run pytest                    # all tests
uv run pytest tests/unit/        # unit only
uv run pytest tests/integration/ # integration only
uv run pytest tests/e2e/         # end-to-end
uv run pytest -k "test_name"     # single test
```

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/login` | Login page |
| `POST` | `/auth/ldap` | Stage 1 — LDAP credential check |
| `POST` | `/auth/otp` | Stage 2 — OTP verify; sets session cookie |
| `GET` | `/auth/logout` | Expire session cookie; redirect to `/login` |
| `GET` | `/auth/config` | Session timeout config for the frontend |
| `GET` | `/health` | Health check |
| `POST` | `/chat` | Synchronous chat |
| `POST` | `/chat/stream` | Streaming chat (SSE) |
| `POST` | `/chart/action` | Edit / add / filter charts |

## Key Docs

- [`docs/`](docs/) — architecture diagrams, graph state walkthrough, agent flow documentation