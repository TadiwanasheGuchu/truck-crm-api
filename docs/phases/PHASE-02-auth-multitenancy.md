# Phase 2 — Authentication & Multi-Tenancy

> **Status:** Not started
> **Depends on:** Phase 1
> **Scope:** Medium (3–5 days)

## Goal

Secure the API. The `User` model already exists (with `password_hash` and
admin/dispatcher/driver roles) but nothing uses it. After this phase, every request is
authenticated, authorized by role, and scoped to the caller's company — this is the
foundation of a multi-tenant SaaS.

## Tasks

### Dependencies
- [ ] Add `bcrypt` (or `passlib[bcrypt]`) for password hashing
- [ ] Add `pyjwt` for JWT tokens
- [ ] Add `python-multipart` (required by OAuth2 password form)

### Core auth
- [ ] `app/core/security.py`: `hash_password`, `verify_password`, `create_access_token`,
      `create_refresh_token`, `decode_token`
- [ ] `POST /api/v1/auth/register` — company signup: creates a `Company` + its first
      `admin` user in one transaction (this becomes the only public write endpoint)
- [ ] `POST /api/v1/auth/login` — OAuth2 password flow, returns access + refresh tokens
- [ ] `POST /api/v1/auth/refresh` — exchange refresh token for a new access token
- [ ] `GET /api/v1/auth/me` — current user profile
- [ ] `POST /api/v1/auth/change-password`

### User management (admin only)
- [ ] User schemas (`UserCreate`, `UserUpdate`, `UserResponse` — never expose `password_hash`)
- [ ] `app/routers/user.py`: admins create/list/deactivate users **within their own company**
- [ ] Fix `User.driver_id`: make it a real `ForeignKey("drivers.id")` so a driver-role user
      links to their `Driver` record
- [ ] `is_active` flag on users; login rejects inactive users

### Authorization & tenancy
- [ ] `get_current_user` dependency (validates JWT, loads user)
- [ ] `require_roles(...)` dependency factory (e.g. `Depends(require_roles("admin", "dispatcher"))`)
- [ ] **Company scoping everywhere**: every existing query gains
      `.filter(Model.company_id == current_user.company_id)`; every create sets `company_id`
      from the token, never from the request body
- [ ] Add `company_id` to models that are missing it (verify: trucks, drivers, clients all have it)
- [ ] Remove/lock the open `POST /companies` endpoint (companies are created via signup only;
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

- [ ] Unauthenticated requests to any non-auth endpoint return 401
- [ ] A user from company A can never read or modify company B's data (test this explicitly)
- [ ] A driver-role token cannot create trucks/clients/trips (403)
- [ ] Passwords stored only as bcrypt hashes; tokens expire and refresh works
- [ ] Tests cover login, refresh, role denial, and cross-tenant isolation
