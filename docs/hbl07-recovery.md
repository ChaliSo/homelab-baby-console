# HBL-07 backup, degradation and rollback runbook

## Scope and safety

The recovery set contains two consistent SQLite snapshots:

- Baby Buddy data, users, permissions and immutable router revisions.
- Bridge idempotency claims, audit events and the cached last-known-good router
  revision.

Stop application writers before a production restore. The restore command keeps
timestamped `*.pre-restore-*` copies of any target databases, but it does not
stop containers and must never point both test and production at the same file.

## Backup and isolated restore

```sh
scripts/hbl07-recovery backup \
  /path/to/babybuddy/db.sqlite3 \
  /path/to/bridge/bridge.db \
  /path/to/recovery-sets

scripts/hbl07-recovery verify /path/to/recovery-sets/hbl07-...

scripts/hbl07-recovery restore \
  /path/to/recovery-sets/hbl07-... \
  /isolated/babybuddy/db.sqlite3 \
  /isolated/bridge/bridge.db
```

The manifest verifies SQLite integrity, a normalized logical SHA-256, Baby
Buddy feeding/sleep/diaper counts, the published router revision and checksum,
Bridge idempotency/audit counts, and the cached last-known-good revision and
checksum. A restore is accepted only when all values match.

## Failure-degradation evidence

- Agent offline: `test_offline_agent_does_not_block_simple_query_or_record`
  proves deterministic queries and records stay available.
- Baby Buddy offline: the HBL-02 smoke workflow stops only Baby Buddy, verifies
  no false success, restarts it and writes successfully without clearing Bridge
  state.
- Router control plane offline: `test_bridge_restart_uses_same_last_known_good`
  and the HBL-02 smoke workflow prove the same published revision is loaded from
  the Bridge cache after restart.
- iLink offline: polling health, cursor persistence, bounded retry and admin
  alert tests must pass before a production Go.
- Idempotency across restart: the HBL-02 durable-write/restart/durable-repeat
  sequence proves a repeated message does not create a second record.

## Rollback target

The restore script prints elapsed seconds. The operational objective is less
than 600 seconds from stopped writers to verified restored databases and
healthy containers. Image rollback uses the prior immutable image tag/digest;
never retag or deploy `latest`.
