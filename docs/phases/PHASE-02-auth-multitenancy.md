# Phase 2 — Authentication & Multi-Tenancy

> **Status:** ✅ Complete (2026-07-09)
> **Depends on:** Phase 1
> **Scope:** Medium (3–5 days)

## Goal

Secure the API. The `User` model already exists (with `password_hash` and
admin/dispatcher/driver roles) but nothing uses it. After this phase, every request is
authenticated, authorized by role, and scoped to the caller's company — this is the
foundation of a multi-tenant SaaS.

## Tasks

### Dependencies
- [x] Add `bcrypt` (or `passlib[bcrypt]`) for password hashing
- [x] Add `pyjwt` for JWT tokens
- [x] Add `python-multipart` (required by OAuth2 password form)

### Core auth
- [x] `app/core/security.py`: `hash_password`, `verify_password`, `create_access_token`,
      `create_refresh_token`, `decode_token`
- [x] `POST /api/v1/auth/register` — company signup: creates a `Company` + its first
      `admin` user in one transaction (this becomes the only public write endpoint)
- [x] `POST /api/v1/auth/login` — OAuth2 password flow, returns access + refresh tokens
- [x] `POST /api/v1/auth/refresh` — exchange refresh token for a new access token
- [x] `GET /api/v1/auth/me` — current user profile
- [x] `POST /api/v1/auth/change-password`

### User management (admin only)
- [x] User schemas (`UserCreate`, `UserUpdate`, `UserResponse` — never expose `password_hash`)
- [x] `app/routers/user.py`: admins create/list/deactivate users **within their own company**
- [x] Fix `User.driver_id`: make it a real `ForeignKey("drivers.id")` so a driver-role user
      links to their `Driver` record
- [x] `is_active` flag on users; login rejects inactive users

### Authorization & tenancy
- [x] `get_current_user` dependency (validates JWT, loads user)
- [x] `require_roles(...)` dependency factory (e.g. `Depends(require_roles("admin", "dispatcher"))`)
- [x] **Company scoping everywhere**: every existing query gains
      `.filter(Model.company_id == current_user.company_id)`; every create sets `company_id`
      from the token, never from the request body
- [x] Add `company_id` to models that are missing it (verify: trucks, drivers, clients all have it)
- [x] Remove/lock the open `POST /companies` endpoint (companies are created via signup only;
      a future platform-admin role can manage them)

### Role policy (initial)
| Action | admin | dispatcher | driver |
|---|---|---|---|
| Manage users | ✅ | ❌ | ❌ |
| Manage trucks/drivers/clients | ✅ | ✅ | ❌ |
| Create/assign trips | ✅ | ✅ | ❌ |
| Update own trip segment status | ✅ | ✅ | ✅ (own only) |
| View financials (later phases) | ✅ | ❌ | own settlements |

## Acceptance criteria

- [x] Unauthenticated requests to any non-auth endpoint return 401
- [x] A user from company A can never read or modify company B's data (test this explicitly)
- [x] A driver-role token cannot create trucks/clients/trips (403)
- [x] Passwords stored only as bcrypt hashes; tokens expire and refresh works
- [x] Tests cover login, refresh, role denial, and cross-tenant isolation
