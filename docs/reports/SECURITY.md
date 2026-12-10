# Security Architecture

ZeroOut handles medicine-inventory decisions for a multi-facility network, so the
security model is **defence in depth**: credential hardening, token scoping,
object-level authorization, transport hardening, and secret custody.

---

## 1. Authentication

| Control | Implementation |
|---|---|
| Password hashing | **Argon2id** via `argon2-cffi` — `backend/app/core/security.py::hash_password` / `verify_password` |
| Token issuance | Typed JWT HS256 (`type=access|refresh`, `exp` + `iat` + unique `jti`) — `create_access_token` / `create_refresh_token` in `core/security.py` |
| Browser session storage | **`httpOnly`, `SameSite=Lax` cookies** (`Secure` in production): 15-minute access cookie + 7-day rotating refresh cookie; **no JWT in web storage, and login/refresh JSON bodies contain neither `access_token` nor `refresh_token` by default** (only `{user, token_type: "cookie"}`). CLI/API clients may explicitly opt in to Bearer tokens in the JSON body by sending header `X-Token-Response: bearer`; `Authorization: Bearer …` remains accepted on requests for those clients only |
| Refresh rotation + revocation | `POST /api/auth/refresh` revokes the presented refresh `jti` (persisted in `refresh_tokens`, Alembic) and issues a fresh pair; `POST /api/auth/logout` revokes the access `jti` (`revoked_tokens` denylist, checked on every request) and all active refresh tokens, then clears the cookies. Reuse of a rotated/revoked refresh token returns **401** |
| Token validation | `decode_access_token` catches `PyJWTError`, rejects wrong token `type`/revoked `jti`, and fails closed |
| Session lifetime | Access token **15 minutes** (`ACCESS_TOKEN_EXPIRE_MINUTES`, configurable via env); refresh token 7 days, single-use (rotated) |
| Password policy | **Minimum 8 characters** on login, registration and user update; **12 characters** for System Administrator creation/bootstrap — enforced identically in backend Pydantic (`schemas/auth.py`) and frontend Zod (`LoginPage`, `UsersPage`) |
| Account lockout | **5 consecutive failed logins** lock the account for 15 minutes (`User.failed_login_count` / `locked_until`) and return **429** — including for the correct password while locked — in addition to IP rate limiting |
| Login throttling | `slowapi` **15 requests/minute** on `POST /api/auth/login` — `api/auth.py`; shared-store storage via `RATE_LIMIT_STORAGE_URI` with `REDIS_URL` fallback (default `memory://` is per-instance only and logs a structured `rate_limit_storage_memory_in_production` warning at production startup; set `REDIS_URL`/`RATE_LIMIT_STORAGE_URI=redis://...` on Render/Vercel) |
| Inactive accounts | Rejected at login *and* on every request (`get_current_user`) |
| User-enumeration timing | Unknown emails still run a full Argon2id verification against `DUMMY_PASSWORD_HASH` (`security.py`) so responses are timing-indistinguishable (CWE-208) |

Passwords are never logged, never returned, and never stored in plaintext. `UserOut`
exposes no hash field.

## 2. Authorization — RBAC + Object-Level Scoping

Four roles are defined in `backend/app/core/permissions.py`:

```
System Administrator · Network Administrator · Facility Manager · Procurement Officer
```

**Two independent checks are required for any facility-scoped object:**

1. **Role gate** — `require_roles([...])` on the route.
2. **Object-level gate** — `verify_facility_access(user, facility_id)` and
   `resolve_facility_scope(user, requested_facility)`.

Network-wide roles (System Admin, Network Admin, Procurement Officer) pass the object
gate; a **Facility Manager may only touch their own facility**. Scoping is **fail-closed**:
a Facility Manager with `facility_id is None` gets `403` from `resolve_facility_scope`
(`utils/queries.py`) and empty list results — never unscoped network access. The same
object gate covers prediction-by-ID/compare, alert resolution, PO receipt (role-gated to
System/Network Admin, Procurement Officer, or the owning Facility Manager), transfer
dispatch (source facility) and receipt (destination facility), the dashboard activity
feed, reports summary/CSV export, and assistant evidence (scoped users never see other
facilities' pending recommendations — including in the Gemini prompt). Global audit logs
and network-wide redistribution analysis are restricted to System/Network Administrators.
Proof: `tests/test_security_bola.py` (403 regression suite for every route above).

Applied to the highest-risk route, `POST /api/transfers`:

```python
@router.post("", response_model=TransferOut, status_code=201)
def propose_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([
        ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN,
        ROLE_FACILITY_MANAGER, ROLE_PROCUREMENT_OFFICER,
    ])),
):
    # A facility-scoped user may only propose transfers out of their own facility.
    verify_facility_access(current_user, payload.source_facility_id)
```

Proof: `tests/test_security_controls.py::test_cross_facility_transfer_is_forbidden`
asserts **403** when a Facility Manager targets another facility's batch.

## 3. Transport & Browser Hardening

`backend/app/main.py` installs a security-header middleware on **every** response,
including errors:

| Header | Value | Purpose |
|---|---|---|
| `X-Content-Type-Options` | `nosniff` | Blocks MIME confusion |
| `X-Frame-Options` | `DENY` | Blocks clickjacking |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Limits referrer leakage |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=(), payment=()` | Disables unused powerful APIs |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'` | Blocks injected script/object execution and `<style>`-element injection |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` | **Production only** |
| `Cache-Control` (SPA shell) | `no-cache, no-store, must-revalidate` on HTML (`/` and `/index.html` in `vercel.json`; set in `main.py::add_cache_headers`); `public, max-age=31536000, immutable` on hashed `/assets/*` | Prevents stale `index.html` referencing vanished chunks after deploy |

CSP is intentionally omitted for `/docs`, `/redoc`, and `/openapi.json` so Swagger UI
can load its own assets. Verified against the production build: Vite emits only external
module/CSS assets (no inline script), Recharts SVG styling uses inline `style=` attributes
which `style-src-attr 'unsafe-inline'` permits while `style-src 'self'` blocks injected
`<style>` elements; `script-src 'self'` remains strictly enforced
(no inline script is ever emitted); inline SVG is not governed by `img-src`, no webfont is
loaded, and the API client uses a same-origin relative `baseURL`, so `connect-src 'self'`
never blocks application traffic. CORS is an explicit allow-list (`CORS_ORIGINS`), never `*`
with credentials. `TrustedHostMiddleware` is enabled when `ENVIRONMENT=production`. Interactive
Swagger/OpenAPI docs are disabled entirely in production (`docs_url=None`, `redoc_url=None`,
`openapi_url=None` in `main.py`, gated by `_is_production()`).

Proof: `test_security_headers_present_on_api_responses`,
`test_security_headers_present_on_error_responses`, `test_csp_is_not_applied_to_openapi_docs`,
`test_hsts_only_in_production`.

## 4. Path Traversal (CWE-22)

The SPA catch-all never trusts the request path. `resolve_static_candidate()` resolves
the candidate and requires it to remain **inside** the built frontend directory:

```python
dist_root = FRONTEND_DIST.resolve()
candidate = (dist_root / full_path).resolve()
if full_path and candidate.is_relative_to(dist_root) and candidate.is_file():
    return candidate
return None    # → caller falls back to index.html
```

Proof: `test_spa_candidate_rejects_traversal` (unit, includes `nested/../../secret.txt`)
and `test_spa_does_not_serve_files_outside_dist` (HTTP, includes `%2e%2e%2f`).

## 5. Information Disclosure (CWE-209)

`GET /health` previously echoed `str(exc)` — including driver and DSN details. It now
logs the exception server-side and returns a constant payload:

```json
{ "status": "unhealthy", "database": "error" }
```

Proof: `test_health_error_is_sanitized` injects a DSN-bearing exception and asserts the
secret never appears in the response body.

## 6. Secret Custody

| Secret | Storage | Notes |
|---|---|---|
| `SECRET_KEY` | env / Render `generateValue` | **no hardcoded fallback exists** (`core/config.py` defaults to empty); never committed; `.env` is git-ignored; startup **fails fast** (`RuntimeError` in `main.py::validate_production_secret`) when the secret is missing, contains a known placeholder substring (`dev-insecure`, `replace-with`, `changeme`, `your-secret`, `placeholder`, `example`, `secret-key-min`, …), is shorter than 32 chars (production), or has trivial entropy (<10 distinct characters) — the shipped `.env.example` placeholder `REPLACE_WITH_32_CHAR_RANDOM_SECRET` is therefore rejected. The pytest suite supplies an explicit test-only secret via `tests/conftest.py` |
| `GEMINI_API_KEY` | env only | optional — app degrades to deterministic mode |
| Database URL | env | SQLite fallback for local dev only |
| JWT | `httpOnly` cookies (browser) / `Authorization: Bearer` (API/CLI fallback) | access cookie `SameSite=Lax`, `Secure` in production, 15-min `max_age`; refresh cookie scoped to `/api/auth`; server-side `jti` revocation store (`refresh_tokens` + `revoked_tokens`) |
| Demo seed accounts | **Local Development / Demo Seed Only (disabled in production)** | `seed_database()` runs at startup only when `ENVIRONMENT != production` or `ALLOW_DEMO_SEED=true`; in production the initial admin is bootstrapped solely from `ADMIN_EMAIL`/`ADMIN_PASSWORD` (min 12 chars, startup fails cleanly when unset with zero users) and no default demo account is ever created; seeded sandbox accounts carry `must_change_password=False` (reachable only via server-gated `POST /api/auth/demo-login`, gated separately by `ALLOW_PUBLIC_DEMO_LOGIN` — default `False` in production / `True` elsewhere: production **never** issues `system_admin`/`network_admin` unauthenticated (403 `Privileged roles require credentialed authentication in production`) and allows at most `facility_manager`/`procurement_officer` when explicitly enabled, while non-production keeps all four demo roles; `GET /api/auth/session` returns the permitted `demo_roles` and the login page renders only those); API-created users and the bootstrap admin carry `must_change_password=True` and are 403-gated (`Password change required`) on every protected route except `/api/auth/me`, `/api/auth/session`, `/api/auth/change-password`, `/api/auth/logout` until they rotate it; there is no JS-readable session cookie — identity comes solely from the httpOnly cookies via `GET /api/auth/session` |
| Demo reset endpoint | `POST /api/admin/reset-demo` | **403 in production** unless `ALLOW_DEMO_SEED=true`; the force-reset seed runs in a single transaction (one commit; rollback leaves the DB intact) |

**Gemini key is transmitted in the `x-goog-api-key` header**, never in the query
string, so it cannot leak through proxy/access logs:

```python
resp = client.post(url, json=payload, headers={"x-goog-api-key": gemini_key})
```

Proof: `.env.example` ships empty values; `test_repository_ships_no_secrets_or_databases`
fails the build if a `.env` or SQLite database ever appears in the repository root.

## 7. Abuse & Cost Control

| Route | Limit | Rationale |
|---|---|---|
| `POST /api/auth/login` | 15/min | credential stuffing |
| `POST /api/auth/refresh` | 30/min | refresh-token guessing / rotation abuse (429 after the limit) |
| `POST /api/auth/logout` | 30/min | session-termination abuse |
| `POST /api/assistant/chat` | 20/min | paid LLM invocations |
| `POST /api/admin/reset-demo` | 3/min | full reseed + re-forecast (expensive) |
| `POST /api/predictions/run` | 10/min | ML retrain over up to 356 facility-medicine pairs |
| `POST /api/redistribution/analyze` | 5/min | MIP solve + pending-recommendation rewrite |
| `POST /api/procurement/analyze` | 10/min | network procurement recomputation |
| `POST /api/simulation/run` | 10/min | what-if simulation recomputation |

Proof: `test_rate_limiter_registry_covers_sensitive_routes` (all six registered) and
`test_login_rate_limit_returns_429` (real 429 after the 15th attempt).
Object-level authorization proof: `tests/test_security_bola.py` asserts 403 for
cross-facility alert resolve, PO receive, prediction-by-ID/compare, redistribution
analyze, audit-log reads, and transfer dispatch/receive, plus the fail-closed
facility-less-manager case.

## 8. Data Integrity

- **Parameterised SQL only** — SQLAlchemy ORM/Core expressions; no string-built SQL.
- **Atomic stock mutations** — transfer approve/reject/dispatch/receive and PO receive lock
  rows in deterministic order (`Transfer`/`PurchaseOrder` → `Inventory` → `MedicineBatch`,
  ordered by `id`) with `with_for_update()` (enforced on PostgreSQL, no-op on SQLite);
  procurement-recommendation approve/reject lock the recommendation row the same way.
  All batch/inventory counters are mutated only while those locks are held.
  Procurement approve/reject only transition from `pending` (otherwise **409 Conflict**).
  Direct transfer creation and dispatch both enforce the solver's rules: batch must survive
  `ceil(transit) + 7d` and its storage must match the medicine's requirement
  (`transfer_service.py::_validate_batch_transferable`).
- **Immutable audit trail** — `AuditLog` rows for login, CRUD, transfers, procurement,
  redistribution, and reseeds (`utils/audit.py`).
- **Input constraints** — `quantity > 0`, coordinates bounded, `min_length` on text,
  enums validated in the router, `planning_period_days` bounded 7–180.
- **Referential integrity** — FK targets are existence-checked on writes (user register/
  update, PO create, transfer destination) and any remaining `IntegrityError` maps to a
  clean sanitized **422** (`main.py::integrity_error_handler`), never a 500 with driver detail.
- **Worker status (CWE-209)** — prediction-worker failures log full detail server-side;
  `/api/predictions/status` exposes only the generic string
  `"Prediction warmup failed; see server logs"`. Both `persisted_predictions` and
  `last_count` are facility-scoped for facility-scoped callers (a scoped manager never
  sees the network-wide worker count).

## 9. OWASP Top 10 (2021) Mapping

| Risk | Control |
|---|---|
| A01 Broken Access Control | RBAC + `verify_facility_access` on every facility-scoped route |
| A02 Cryptographic Failures | Argon2id, HS256 JWT, HSTS in production |
| A03 Injection | Pydantic validation + SQLAlchemy parameterisation |
| A04 Insecure Design | Human-in-the-loop approvals, safety-stock invariants |
| A05 Security Misconfiguration | Explicit CORS, TrustedHost, CSP, no debug in prod |
| A06 Vulnerable Components | Lockfile-pinned installs (`package-lock.json`, `npm ci` in CI/Docker/Render/`build.sh`); production `npm audit --omit=dev` = **0 vulnerabilities** on the final run (exit 0). Full `npm audit` = **2 moderate** entries (exit 1): the `vitest`/`@vitest/coverage-v8` version-range advisories for GHSA-82fw-gwwq-j7x9 on the retained clean non-breaking vitest 3.2.7 line — the resolved `@vitest/mocker` 4.1.12, `tinypool` 2.2.0, `glob` 14.0.9 and `minimatch` 11.0.12 are patched via `package.json` overrides, and vitest 4/5 was rejected after live trials showed its v8 coverage accounting fell to 82.25 % statements and jsdom began reporting uncaught errors to stderr; backend direct dependencies exact-pinned cross-platform in `requirements.txt`; `ruff` + `oxlint` gates in CI. Remaining full-audit advisories are dev-toolchain-only (Vitest packages, not in the production bundle) |
| A07 Auth Failures | Argon2 + login/refresh/logout throttling + per-account lockout (5 failures -> 15-min lock) + inactive-account rejection + httpOnly rotating sessions with `jti` revocation (default JSON bodies carry no tokens; Bearer only via explicit `X-Token-Response: bearer` opt-in) |
| A08 Data Integrity Failures | Audit log + reconciliation on every stock mutation |
| A09 Logging Failures | Server-side `logger.exception`, no client-side detail |
| A10 SSRF | No user-supplied URLs are fetched; Gemini host is fixed |
