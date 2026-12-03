# HBL-05 security and permission matrix

This is the frozen authorization contract for the Homelab Baby Buddy control
plane and Bridge. A role not explicitly allowed below is denied by default.

## Baby Buddy

| Surface | Method/action | Admin | Caregiver | Viewer | Enforcement |
| --- | --- | --- | --- | --- | --- |
| Login, dashboard, history | Read | Allow | Allow with model `view_*` grants | Allow with model `view_*` grants | Django session plus model permissions |
| Model API (`feedings`, `sleep`, `changes`, `temperature`, timers and other registered resources) | GET/HEAD | Allow | Allow with model `view_*` grants | Allow with model `view_*` grants | `BabyBuddyDjangoModelPermissions` |
| Model API | POST | Allow | Allow with matching `add_*` grant | Deny (403) | `BabyBuddyDjangoModelPermissions` |
| Model API | PATCH/PUT | Allow | Allow with matching `change_*` grant | Deny (403) | `BabyBuddyDjangoModelPermissions` |
| Model API | DELETE | Allow | Deny unless explicitly granted | Deny (403) | `BabyBuddyDjangoModelPermissions` |
| Dashboard quick record/action | Write | Allow | Allow with matching `add_*` grant | Deny (403, no object created) | Per-record server-side permission check |
| Router settings | Read, simulate, save, publish, rollback | Allow | Deny (403) | Deny (403) | `StaffOnlyMixin` plus CSRF middleware |
| Published router config | GET | Allow with token/session | Allow with token/session | Allow with token/session | Authenticated, read-only API |
| Published router config | POST/PATCH/DELETE | Deny (405) | Deny (405) | Deny (405) | GET-only API view |
| User/site administration | Any | Allow with staff and matching admin grant | Deny | Deny | `StaffOnlyMixin` plus Django permissions |

`admin` maps to a staff/superuser account. `caregiver` maps to a non-staff
account with only the necessary `view_*` and `add_*` grants. `viewer` maps to a
non-staff account with `view_*` grants and no add/change/delete grants.

## Bridge and Agent Runner

| Endpoint or ingress | Admin | Caregiver | Viewer | Authentication and side effects |
| --- | --- | --- | --- | --- |
| `GET /health`, `/ready`, `/metrics` | Allow | Allow | Allow | Read-only operational status |
| `GET /api/router-config/status`, `/api/extensions/status` | Allow | Allow | Allow | Read-only, contains no credentials |
| `POST /api/notify` | Allow | Allow | Deny (403) | Bearer token, rate limit, idempotency key, audit event |
| `POST /api/ha/events` | Allow to trusted HA integration only | Deny | Deny | Independent webhook secret, fixed event allowlist, idempotency and audit |
| `POST /api/channels/feishu/events` | Signed channel callback | Signed channel callback | Signed channel callback | Feishu verification; only private text is normalized |
| `POST /api/dev/fake-message` | Development only | Development only | Development only | Disabled outside development and protected by a separate ingress token |
| Bound message query | Allow | Allow | Allow | Deterministic read-only routing |
| Bound message record | Allow | Allow | Deny with no Baby Buddy call | Role checked before the write; every attempt is audited |
| Bound message complex question | Allow | Allow | Allow | Agent gets minimized aggregate context only |
| `POST Agent Runner /ask` | Bridge only | Bridge only | Bridge only | Internal bearer token; no public/user direct access |

Agent providers expose only `agent.ask`. The capability registry rejects unknown
capabilities, so providers cannot gain record deletion, Home Assistant
administration, NAS filesystem, shell, or generic command execution.

## Audit and replay contract

- Router draft save, publish and rollback create immutable Baby Buddy audit events.
- Bridge notifications, record attempts and Agent forwards create append-only audit
  events. Record events store only record type, outcome and exception class.
- Notification and Baby Buddy write idempotency claims are durable in SQLite.
  Unknown remote outcomes keep the claim and are never retried automatically.
- Logs and audit payloads redact `Authorization`, tokens, cookies,
  `context_token`, raw family questions and provider credentials.
