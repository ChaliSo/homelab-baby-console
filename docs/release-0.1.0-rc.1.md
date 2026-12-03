# HomeLab Baby Console 0.1.0-rc.1

## Supported release profile

- Stable for household use: Baby Buddy Web UI, Telegram private-chat transport,
  deterministic read/write routes, idempotency, audit, backup and rollback.
- Experimental: iLink, Feishu, Home Assistant event writes and Agent providers.
- Excluded: the archived Apple-platform experiment. Xcode is not required.

## Upgrade

1. Back up the Baby Buddy and Bridge SQLite databases and verify both snapshots.
2. Preserve the current image IDs, Compose file and `secrets/bridge.env`.
3. Load the versioned `0.1.0-rc.1` images; never retag them as `latest`.
4. Recreate Baby Buddy first and wait for its health endpoint, then recreate the
   Bridge so Alembic migrations run against the preserved Bridge volume.
5. Verify Baby Buddy `/login`, Bridge `/ready`, Telegram Bot API identity, and one
   private-chat query that does not write data.

If the NAS cannot complete the pinned LinuxServer registry pull,
`babybuddy-custom/Dockerfile.nas-upgrade` may be used with the exact immutable
image ID of the currently verified Baby Buddy runtime. Record that base ID in
the build manifest; never pass a mutable tag to this fallback.

## Rollback

1. Stop Bridge writers.
2. Restore the verified pre-upgrade SQLite snapshots if a migration or write
   occurred after deployment.
3. Recreate both services from the recorded pre-release image IDs and unchanged
   secrets file.
4. Verify `/login`, `/ready`, Telegram polling, and database counts. The recovery
   objective remains under ten minutes.

## Deliverables

- Three `linux/amd64`, immutable version-tagged images: Baby Buddy, Bridge and
  Agent Runner.
- Deterministic source archive plus SHA-256 checksum.
- Build manifest plus SHA-256 checksum.
- SPDX 2.3 JSON SBOM plus SHA-256 checksum.
