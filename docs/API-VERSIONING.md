# API versioning policy

All endpoints live under `/api/v1`. Three audiences share it, separated by tag
and path prefix so each frontend team consumes a clean surface:

| Audience        | Paths                     | OpenAPI tags        | Auth                            |
|-----------------|---------------------------|---------------------|---------------------------------|
| Internal (office) | everything not below    | per-domain tags     | `admin` / `dispatcher` / `driver` |
| Customer portal | `/api/v1/portal/*`, `/api/v1/track/*` | `Portal` | `client_user` (or none for `/track`) |
| Driver mobile   | `/api/v1/driver/*`        | `Driver app`        | `driver`                        |

## Rules for changes within v1

- **Additive only.** New endpoints, new optional request fields, and new
  response fields may be added at any time. Clients must ignore unknown
  response fields.
- **Never within v1:** removing or renaming endpoints/fields, changing field
  types or semantics, tightening validation on existing fields, changing
  status codes for existing outcomes.
- Enum-valued response fields may gain new values; clients must treat unknown
  enum values as "other".
- Breaking changes require a new prefix (`/api/v2/...`) and a deprecation
  window during which both versions run.

## Client account isolation

`client_user` accounts are rejected by every internal endpoint at the
dependency layer (`get_current_user`); they can only reach `/api/v1/auth/*`
and `/api/v1/portal/*`. Treat any hole in that wall as a security bug, not a
compatibility issue.
