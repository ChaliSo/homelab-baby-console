# Changelog

## 0.1.0-rc.1 — 2026-08-09

First household release candidate of HomeLab Baby Console.

- Customized Baby Buddy care dashboard, quick recording, timeline, sleep focus,
  memory photos, solid-food tracking, responsive UI, and accessibility fixes.
- Versioned router control plane with last-known-good fallback.
- Telegram message channel with durable offsets and redacted transport errors.
- Deterministic care commands, idempotent writes, role enforcement, audit events,
  and confirmation gates for sensitive writes.
- Optional Agent provider isolated from Baby Buddy, Home Assistant, NAS, and
  administrative capabilities.
- Backup/restore, degradation, rollback, reproducible image, source archive, and
  SPDX SBOM tooling.

Known limitations:

- Telegram recovery after a NAS-wide restart depends on container startup order;
  health checks detect an unhealthy long poll, but recovery notifications remain
  best effort.
- iLink, Feishu, and Agent providers remain experimental. Telegram and the
  deterministic Baby Buddy path are the supported household configuration.
