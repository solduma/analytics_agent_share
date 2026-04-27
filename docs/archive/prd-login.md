# PRD: Custom Login — LDAP + OTP Authentication

**Status:** Active  
**Date:** 2026-04-15  
**Scope:** `packages/api/`, `packages/ui/`, `docs/`, `.env.example`

---

## 1. Overview

The current login uses Chainlit's built-in `@cl.password_auth_callback` backed by a static
JSON user store (`AUTH_USERS_JSON`). This PRD specifies replacing it with enterprise
authentication:

- **Custom login page** (ID + Password) served by FastAPI, with an OTP popup on the same page after LDAP passes
- **LDAP** for identity and password verification (`ldap3`, pure Python)
- **OTP SDK** (Java JAR) for second-factor verification, bridged via subprocess
- **JWT cookie** issued on success, validated by Chainlit via `@cl.header_auth_callback`

The login is a two-step flow on a single page: credentials first, OTP popup second. This gives
clear separation of factors and avoids showing the OTP field until identity is confirmed.
Chainlit's built-in callback only accepts `(username, password)` — the custom FastAPI login page
+ header-auth approach is the only path to a proper multi-factor login gate.

---

## 2. Login Page

Served at `GET /login` from the FastAPI API service. The page has two sequential stages rendered
in the same browser view.

**Stage 1 — Credentials form (initial state)**

| Field | Type | Visible | Source |
|---|---|---|---|
| ID | `text` | Yes | User input |
| Password | `password` | Yes | User input |

- Submits to `POST /auth/ldap`
- On LDAP success: Stage 2 popup appears (no page navigation)
- On failure: inline error message, form stays in Stage 1

**Stage 2 — OTP popup (shown after LDAP passes)**

| Field | Type | Visible | Source |
|---|---|---|---|
| OTP Code | `text` (numeric) | Yes | User input (device app) |
| CompanyCode | — | **No** | `OTP_COMPANY_CODE` env var (`tcapital` Dev / `pcapital` Prod) |
| asstsq | — | **No** | Fixed value from `OTP_ASSTSQ` env var |
| userIP | — | **No** | Client IP from HTTP request |

- Appears as an overlay/modal on top of Stage 1 (ID/PW fields grayed out behind it)
- Submits to `POST /auth/otp` with the pre-auth token issued by Stage 1
- On OTP success: JWT cookie set, redirect to Chainlit
- On failure: inline error in popup; user may retry OTP without re-entering credentials

- Branding: page styled to match Chainlit dark theme; company logo pending (tracked in Open Questions)
- Error states: invalid credentials, OTP failure, system error (distinct messages per stage)

---

## 3. Authentication Flow

```
Browser
  └─ GET /login  (FastAPI — custom HTML)
       │  user enters ID + Password
       ▼
  POST /auth/ldap  (FastAPI — Step 1)
  │   body: { id, password }
  │   bind(DN=LDAP_BIND_DN_TEMPLATE.format(username=id), password=password)
  │   ├─ fail → 401  {"detail": "invalid_credentials"}
  │   └─ ok   → fetch attributes: cn, department, mail, role
  │             issue short-lived pre-auth token
  │             (signed JWT, exp=5 min, contains user attrs, no session scope)
  │             return 200  {"pre_auth_token": "<token>"}
       │
       │  browser stores pre_auth_token in memory; OTP popup appears
       ▼
  POST /auth/otp  (FastAPI — Step 2)
  │   body: { pre_auth_token, otp }
  │   validate pre_auth_token signature + expiry
  │   ├─ invalid/expired → 401  {"detail": "session_expired"}  (popup shows re-login prompt)
  │   extract: user attrs from pre_auth_token
  │   asstsq = OTP_ASSTSQ  (fixed env var)
  │   userIP = client IP from request
  │   subprocess: java -jar $OTP_JAR_PATH \
  │                 $OTP_COMPANY_CODE $ID $OTP $asstsq $userIP
  │   parse stdout:
  │     "0"    → success
  │     "6000" → wrong OTP  → 401  {"detail": "otp_failed"}   (popup stays, retry allowed)
  │     other  → system err → 500  {"detail": "otp_system_error"}
  │   └─ ok → issue session JWT
  │             payload: { user_id, username, name, department_id, roles[], iat, exp }
  │             algorithm: HS256,  secret: CHAINLIT_AUTH_SECRET
  │             expiry: 8 h  (LOGIN_JWT_EXPIRY_HOURS, default 8)
  │             Set-Cookie: auth_token=<JWT>; HttpOnly; Path=/; SameSite=Lax
  │             return 200  {"redirect": LOGIN_CHAINLIT_URL}
       │
       │  browser follows redirect
       ▼
  Chainlit  (with auth_token cookie)
  @cl.header_auth_callback(headers)
    parse auth_token from Cookie header
    validate JWT signature + expiry
    ├─ invalid / missing → return None → 401
    └─ valid             → return cl.User(
                               identifier=user_id,
                               metadata={roles, username, name, department_id}
                           )

  On Chainlit 401:
    public/auth_redirect.js → window.location = LOGIN_BASE_URL + "/login"
```

**API endpoints summary:**

| Endpoint | Method | Input | Success response |
|---|---|---|---|
| `/login` | GET | — | HTML page |
| `/auth/ldap` | POST | `{id, password}` | `200 {pre_auth_token}` |
| `/auth/otp` | POST | `{pre_auth_token, otp}` | `200 {redirect}` + Set-Cookie |

---

## 4. LDAP Integration

| Item | Detail |
|---|---|
| Library | `ldap3` (pure Python, no C extension, no Docker) |
| Auth strategy | SIMPLE bind using per-user DN |
| Bind DN template | `LDAP_BIND_DN_TEMPLATE`, e.g. `uid={username},ou=people,dc=corp,dc=com` |
| Attribute mapping | Configurable via env vars (org-specific schema — see §7) |
| TLS | `LDAP_USE_TLS=true` enables LDAP over TLS (`ldaps://` or STARTTLS) |

**Dev mock:** `ldap3` `MockSyncStrategy` — in-process, no external server needed.  
Seeded from `AUTH_USERS_JSON` (existing mechanism, no new test-user format required).  
Activated when `LDAP_MOCK=true` (auto-set when `APP_ENV=dev`).

---

## 5. OTP Integration

The OTP SDK is supplied as a Java library JAR (`com.hdcc.otp.services.biz.Client`).

**Bridge method: subprocess**

```
java -jar $OTP_JAR_PATH <companycode> <id> <otp> <asstsq> <userip>
```

A thin Java CLI wrapper (`otp-cli.jar`) is needed:

```java
// OtpCli.java — accepts 5 positional args, prints result to stdout, exits 0
public class OtpCli {
    public static void main(String[] args) throws Exception {
        String companyCode = args[0], id = args[1], otp = args[2],
               asstsq = args[3], userIp = args[4];
        com.hdcc.otp.services.biz.Client client =
            new com.hdcc.otp.services.biz.Client();
        System.out.println(client.certifyOTP(companyCode, id, otp, asstsq, userIp));
    }
}
```

Built once into a fat JAR (includes `otp-sdk.jar` on the classpath).  
Stored at `packages/api/lib/otp-cli.jar` (path overridable via `OTP_JAR_PATH`).  
Requires `java` on the host PATH — no Docker dependency.

**Result codes:**

| Code | Meaning |
|---|---|
| `"0"` | Success |
| `"6000"` | OTP failure (wrong code or expired) |
| anything else | System / configuration error |

**asstsq:** fixed value configured via `OTP_ASSTSQ` env var.

**CompanyCode:** fixed per deployment via `OTP_COMPANY_CODE` env var.
- `tcapital` — Dev environment
- `pcapital` — Prod environment

**Dev mock:** `OTP_MOCK=true` → Python stub returns `"0"` without invoking the JVM.  
Auto-set when `APP_ENV=dev`.

---

## 6. Chainlit Integration Changes

| Component | Current | New |
|---|---|---|
| Auth callback | `@cl.password_auth_callback` | `@cl.header_auth_callback` |
| Credential check | `verify_user(username, password)` in `auth.py` | `decode_session_jwt(token)` in `auth/jwt.py` |
| User store | `AUTH_USERS_JSON` | LDAP (JWT carries user attributes) |
| Login page | Chainlit built-in | FastAPI custom HTML |
| Unauthenticated redirect | Chainlit built-in | `public/auth_redirect.js` |

**Files affected in `packages/ui/`:**

- `src/analytics_agent_ui/auth.py` — replace `verify_user` with `decode_session_jwt(token: str) → dict | None` (mirrors `packages/api/src/analytics_agent_api/auth/jwt.py`)
- `src/analytics_agent_ui/app.py` — replace `@cl.password_auth_callback` block with `@cl.header_auth_callback`
- `src/analytics_agent_ui/public/auth_redirect.js` — new; detects 401 / unauthenticated state and redirects to `LOGIN_BASE_URL/login`
- `.chainlit/config.toml` — add `custom_js = "/public/auth_redirect.js"` under `[UI]`

**New files in `packages/api/`:**

- `src/analytics_agent_api/auth/login_router.py` — `GET /login`, `POST /auth/ldap`, `POST /auth/otp`; OTP subprocess call inline; mock path for both LDAP and OTP
- `src/analytics_agent_api/auth/jwt.py` — `issue_pre_auth_jwt`, `decode_pre_auth_jwt`, `issue_session_jwt`, `decode_session_jwt` (stdlib HS256, no extra dependency)
- `src/analytics_agent_api/auth/login.html` — self-contained login page (Stage 1 form + Stage 2 OTP overlay)
- `src/analytics_agent_api/auth/static/logo.png` — placeholder logo (replace with actual asset)
- `packages/api/lib/otp-cli.jar` — thin Java CLI wrapper to build (see §5); not yet present

**Remaining TODOs in `packages/api/`:**

- `auth/login_router.py` — wire real `ldap3` LDAP client (currently raises 501 when `LDAP_MOCK=false`)
- `auth/login_router.py` — real OTP subprocess path already implemented; requires `otp-cli.jar` to exist at `OTP_JAR_PATH`
- `pyproject.toml` — add `ldap3` to dependencies (not yet present)

---

## 7. Configuration

New env vars (append to `.env.example`):

```bash
# LDAP
LDAP_SERVER=ldap://corp.example.com:389
LDAP_BASE_DN=dc=corp,dc=com
LDAP_BIND_DN_TEMPLATE=uid={username},ou=people,dc=corp,dc=com
LDAP_ATTR_NAME=cn
LDAP_ATTR_DEPT=departmentNumber
LDAP_ATTR_ROLE=title
LDAP_USE_TLS=false
LDAP_MOCK=false            # auto-true when APP_ENV=dev

# OTP
OTP_COMPANY_CODE=tcapital  # tcapital=Dev | pcapital=Prod
OTP_JAR_PATH=packages/api/lib/otp-cli.jar
OTP_ASSTSQ=your_asstsq_code_here
OTP_MOCK=false             # auto-true when APP_ENV=dev

# Login routing
LOGIN_BASE_URL=http://localhost:8000
LOGIN_CHAINLIT_URL=http://localhost:8001
LOGIN_JWT_EXPIRY_HOURS=8
LOGIN_COOKIE_SECURE=false      # set true when serving over HTTPS
```

`CHAINLIT_AUTH_SECRET` (existing) is reused as the JWT signing key.  
`AUTH_USERS_JSON` (existing) continues to seed the dev LDAP mock.

---

## 8. Dev Environment

No external services required for authentication in development:

| Component | Dev behavior |
|---|---|
| LDAP | `ldap3` `MockSyncStrategy` in-process; seeded from `AUTH_USERS_JSON` |
| OTP | Python stub returns `"0"` — JVM not invoked |
| JWT | Same HS256 flow as production |
| Cookie | Same `httpOnly` cookie; browser on `localhost` shares it across ports |

Both mocks activate automatically when `APP_ENV=dev`.  
`LDAP_MOCK=true` / `OTP_MOCK=true` can also be set explicitly to override in any environment.

---

## 9. Security Considerations

- **JWT:** HS256, signed with `CHAINLIT_AUTH_SECRET`, 8 h expiry (configurable)
- **Cookie:** `HttpOnly`, `SameSite=Lax`; consider `Secure` flag when behind HTTPS
- **Brute-force:** rate-limit `POST /auth/ldap` and `POST /auth/otp` by IP (implementation TBD)
- **OTP lockout:** behavior on repeated failures depends on SDK — clarify with vendor
- **Error messages:** do not distinguish between "user not found" and "wrong password" in the response (generic `invalid_credentials` to prevent enumeration)
- **LDAP TLS:** `LDAP_USE_TLS=true` should be set in production

---

## 10. Out of Scope (V1)

- OAuth / SAML / SSO
- OTP device enrollment or provisioning
- Password reset / self-service
- Role management UI
- JWT refresh tokens
- Multi-tenant LDAP (one LDAP server per deployment)

---

## 11. Open Questions

| # | Question | Owner |
|---|---|---|
| 1 | LDAP attribute names for name / department / role (org-specific schema) | Infra |
| 2 | Company logo asset to replace `auth/static/logo.png` placeholder | Design |
| 3 | OTP SDK lockout behavior on repeated failures (does the SDK enforce it?) | Backend |
| 4 | JWT expiry policy and whether refresh tokens are required | Backend |
| 5 | `LDAP_USE_TLS` requirement in production (STARTTLS vs ldaps://) | Infra |
