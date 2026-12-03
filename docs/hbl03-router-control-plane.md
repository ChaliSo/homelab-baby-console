# HBL-03 router control plane

HBL-03 adds a versioned router editor to Baby Buddy while keeping Bridge as an
isolated, read-only execution plane.

## Control plane

Staff users can open **Settings → Message routing** at
`/settings/router/`. The page contains four sections:

- **Routes** — edit the versioned JSON draft, validate it, and simulate a match.
- **Channels** — inspect the declared message-channel adapters.
- **Agents** — inspect the declared, allowlisted Agent providers.
- **Audit** — compare draft and published JSON, publish an immutable revision,
  inspect audit events, or roll the published pointer back to an older revision.

Caregiver and viewer accounts receive HTTP 403 for both reads and writes. The
schema accepts only fixed match types, route targets, channels, and Agent
providers. There is no control-plane field or endpoint for Shell commands or Home
Assistant service calls.

The authenticated read-only endpoint is:

```text
GET /api/router-config/published/
Authorization: Token <baby-buddy-api-token>
```

It returns the revision number, SHA-256 checksum, schema version, immutable
payload, and creation timestamp. It exposes no mutation methods.

## Bridge last-known-good

Set `BRIDGE_ROUTER_CONFIG_ENABLED=true` to make Bridge fetch the published
revision during startup using its existing Baby Buddy token. A validated copy is
stored in the `router_config_cache` SQLite table. If Baby Buddy is unavailable on
a later restart, Bridge uses that same validated revision and reports the source
as `last-known-good`.

The non-secret diagnostic endpoint is:

```text
GET /api/router-config/status
```

It returns only the active revision, checksum, and source. If the feature is
enabled but neither the published endpoint nor a cached revision is available,
Bridge remains not-ready.

The HBL-02 local profile seeds and publishes the default revision, enables the
Bridge pull, and verifies that the revision remains unchanged across a Bridge
restart.
