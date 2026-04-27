# Login Implementation Tasks

**PRD:** `docs/prd-login.md`  
**Legend:** `[ ]` pending · `[o]` done

---

## Epic 1 — JWT Foundation

> Unit-testable in isolation; no external dependencies.  
> Tests: `tests/unit/api/auth/test_jwt.py`

- [X] **1.1** Verify `issue_pre_auth_jwt` / `decode_pre_auth_jwt` round-trip with valid payload
- [X] **1.2** Verify pre-auth token rejects expired token (mock `time.time`)
- [X] **1.3** Verify pre-auth token rejects wrong `sub` claim (e.g., a session token)
- [X] **1.4** Verify pre-auth token rejects tampered signature
- [X] **1.5** Verify `issue_session_jwt` / `decode_session_jwt` round-trip; expiry driven by `LOGIN_JWT_EXPIRY_HOURS`
- [X] **1.6** Verify session token rejects expired / tampered / wrong-sub tokens
- [X] **1.7** Verify tokens signed with a different secret are rejected (constant-time compare)

**Epic 1 E2E:** `GET /health` responds 200 (confirms app boots with `jwt.py` imported). `[X]`

---

## Epic 2 — Login Router (mock mode)

> All routes wired in `main.py`; mock paths implemented. Add tests and fill gaps.  
> Tests: `tests/unit/api/auth/test_login_router.py`

- [X] **2.1** Test `GET /login` returns 200 with `Content-Type: text/html`
- [X] **2.2** Test `POST /auth/ldap` (mock) returns `pre_auth_token` for valid non-empty credentials
- [X] **2.3** Test `POST /auth/ldap` (mock) returns 401 `invalid_credentials` for empty id or password
- [X] **2.4** Test `POST /auth/otp` (mock) returns `{"redirect": ...}` and sets `auth_token` cookie on valid pre-auth token + any OTP
- [X] **2.5** Test `POST /auth/otp` returns 401 `session_expired` when pre-auth token is missing / expired
- [X] **2.6** Test `POST /auth/otp` returns 401 `otp_failed` when OTP subprocess returns `"6000"` (mock subprocess)
- [X] **2.7** Test `POST /auth/otp` returns 500 `otp_system_error` when subprocess returns unexpected code
- [X] **2.8** Test `_client_ip`: picks `X-Forwarded-For` first, falls back to `request.client.host`, falls back to `127.0.0.1`
- [X] **2.9** Test `_is_mock`: returns `True` for `APP_ENV=dev`, for explicit `LDAP_MOCK=true`, and `False` otherwise
- [X] **2.10** Test `LOGIN_COOKIE_SECURE=true` env var sets cookie `secure=True`

**Epic 2 E2E:** Start API with `APP_ENV=dev`. Run full mock login flow with `httpx`: credentials → pre-auth token → OTP → cookie set → redirect URL present. `[X]`

---

## Epic 3 — LDAP Integration

> Real LDAP path currently raises 501. Tests: `tests/unit/api/auth/test_ldap_client.py`

- [X] **3.1** Add `ldap3` to `packages/api/pyproject.toml` dependencies; run `uv sync`
- [X] **3.2** Create `packages/api/src/analytics_agent_api/auth/ldap_client.py` — `LDAPClient(server, base_dn, bind_dn_template, attr_map, use_tls)` with `authenticate(username, password) → dict | None`
- [X] **3.3** `authenticate` binds with per-user DN, fetches `cn`, `department`, `mail`, `role` via configured attr env vars, returns user dict on success, `None` on failure
- [X] **3.4** Wire `LDAPClient` into `POST /auth/ldap` (remove `raise HTTPException(501)`)
- [X] **3.5** Dev mock: when `LDAP_MOCK=true`, use `ldap3.MockSyncStrategy` seeded from `AUTH_USERS_JSON`; no external server required
- [X] **3.6** Unit test: mock strategy accepts valid user from `AUTH_USERS_JSON`
- [X] **3.7** Unit test: mock strategy returns `None` for unknown user
- [X] **3.8** Unit test: mock strategy returns `None` for wrong password
- [X] **3.9** Unit test: `POST /auth/ldap` with mock strategy returns pre-auth token with correct user attributes
- [X] **3.10** Unit test: `POST /auth/ldap` with `LDAP_MOCK=false` and no server does not return 501

**Epic 3 E2E:** Start API with `LDAP_MOCK=true` + `AUTH_USERS_JSON` seeded. `POST /auth/ldap` with a seeded user returns pre-auth token containing expected `name`, `department_id`, `roles`. `[X]`

---

## Epic 4 — OTP CLI JAR

> Java wrapper for the OTP SDK. Tests: `tests/unit/api/auth/test_otp_subprocess.py`

- [X] **4.1** Write `packages/api/lib/OtpCli.java` — 5-arg main, calls `com.hdcc.otp.services.biz.Client.certifyOTP(...)`, prints result to stdout, exits 0
- [X] **4.2** Build fat JAR: bundle `otp-sdk.jar` into `packages/api/lib/otp-cli.jar`
- [X] **4.3** Document build steps in `packages/api/lib/README.md`
- [X] **4.4** Unit test: `_call_otp_subprocess` with subprocess mock returns `"0"` on success stdout
- [X] **4.5** Unit test: `_call_otp_subprocess` returns `"6000"` when subprocess prints `"6000"`
- [X] **4.6** Unit test: `_call_otp_subprocess` returns `"error"` on subprocess timeout / exception
- [X] **4.7** Unit test: `OTP_MOCK=true` path never invokes subprocess (assert subprocess not called)

**Epic 4 E2E:** With `otp-cli.jar` present and `OTP_MOCK=false`, `POST /auth/otp` returns either `"0"` or `"6000"` — not `otp_system_error`. `[X]`

---

## Epic 5 — Chainlit Integration

> Replace password auth with header auth.  
> Tests: `tests/unit/ui/test_auth_callback.py`

- [X] **5.1** Add `decode_session_jwt(token: str) → dict | None` to `packages/ui/src/analytics_agent_ui/auth.py` (mirrors `packages/api/src/analytics_agent_api/auth/jwt.py`)
- [X] **5.2** Replace `@cl.password_auth_callback` in `app.py` with `@cl.header_auth_callback(headers)`: parse `auth_token` from `Cookie` header, call `decode_session_jwt`, return `cl.User(identifier=user_id, metadata={...})` on success or `None` on failure
- [X] **5.3** Remove import of `verify_user` from `app.py`
- [X] **5.4** Create `packages/ui/src/analytics_agent_ui/public/auth_redirect.js`: detect Chainlit 401 / unauthenticated state and redirect to `LOGIN_BASE_URL/login`
- [X] **5.5** Add `custom_js = "/public/auth_redirect.js"` under `[UI]` in `.chainlit/config.toml`
- [X] **5.6** Unit test: `decode_session_jwt` in `ui/auth.py` accepts token issued by `api/auth/jwt` and returns correct user dict
- [X] **5.7** Unit test: `decode_session_jwt` returns `None` for expired / tampered token
- [X] **5.8** Unit test: `@cl.header_auth_callback` returns `cl.User` when cookie carries valid session JWT
- [X] **5.9** Unit test: `@cl.header_auth_callback` returns `None` when cookie is absent or token invalid
- [X] **5.10** Unit test: `@cl.header_auth_callback` returns `None` when cookie holds a pre-auth token (wrong `sub`)

**Epic 5 E2E:** Full browser flow — load `/login`, submit mock credentials, submit mock OTP, cookie set, browser follows redirect to Chainlit port 8001, header callback validates cookie and shows chat UI without re-prompting for login. `[X]`

---

## Epic 6 — Configuration & Environment

> Tests: `tests/unit/api/auth/test_env_config.py`

- [X] **6.1** Add all new env vars to `.env.example` (LDAP block + OTP block + Login routing block per PRD §7)
- [X] **6.2** Unit test: `_is_mock("LDAP_MOCK")` returns expected value for each combination of `APP_ENV` and explicit flag
- [X] **6.3** Unit test: missing `CHAINLIT_AUTH_SECRET` falls back to `"dev-secret-change-me"` in both api and ui jwt modules
- [X] **6.4** Unit test: `LOGIN_JWT_EXPIRY_HOURS` env var controls session token expiry (set to `"1"`, verify `exp - iat ≈ 3600`)
- [X] **6.5** Unit test: `LOGIN_COOKIE_SECURE` env var is read correctly by the OTP route

**Epic 6 E2E:** Copy `.env.example` to a temp `.env`, start API with `APP_ENV=dev`, confirm all new endpoints respond without config errors. `[X]`

---

## Epic 7 — Polish & CI

- [X] **7.1** `uv run ruff check --fix && uv run ruff format` across all new/modified files
- [X] **7.2** `uv run pyright` — resolve any type errors in `auth/` and ui `auth.py`
- [X] **7.3** `uv run pytest` — full suite passes with no regressions
