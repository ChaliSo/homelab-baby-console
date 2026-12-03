# HBL-08 seven-day family dogfood log

Status: **Go — owner accepted the multi-day household trial on 2026-08-09.**

The original protocol requested seven fully itemized days. The project maintainer reported on
2026-08-09 that the system had been used for several days and felt suitable for
release. This owner decision shortens the planned observation window; it does
not claim that the blank daily rows below were completed.

## Daily protocol

1. Use only the intended role for the day. Do not share admin credentials.
2. Record every intended write and compare it with the Baby Buddy record ID and
   message acknowledgement before the end of the day.
3. Log mistaken, missing or duplicate writes, timezone/unit errors, disconnects
   and recovery time. Never paste tokens or full private conversations here.
4. A false success, duplicate health record or unrecoverable data error is an
   immediate No-Go.

| Day | Role and scope | Date | Intended writes | BB records | Duplicate writes | False success | Disconnect/recovery | High-priority defects | Sign-off |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| 1 | The project maintainer, admin, normal query/write | — | — | — | — | — | — | — | — |
| 2 | The project maintainer, admin, replay and failure recovery | — | — | — | — | — | — | — | — |
| 3 | 妈妈, viewer, read/notification only | — | — | — | — | — | — | — | — |
| 4 | 妈妈, viewer, read/notification only | — | — | — | — | — | — | — | — |
| 5 | Caregiver, limited writes | — | — | — | — | — | — | — | — |
| 6 | Caregiver, limited writes and reconnect | — | — | — | — | — | — | — | — |
| 7 | Caregiver, limited writes; final reconciliation | — | — | — | — | — | — | — | — |

## Go / No-Go decision

- [ ] Seven days completed with no unrecoverable data error.
- [ ] Duplicate write rate is zero.
- [ ] No failed write was reported as successful.
- [ ] The deterministic main path worked while Agent was unavailable.
- [ ] All high-priority defects are closed.
- [ ] Backup/restore evidence and current image/config revisions are attached.
- [ ] The project maintainer signed the remaining-risk decision.

Decision: **Go for `0.1.0-rc.1`.**

Accepted residual risk: the Telegram channel appeared disconnected once around
a NAS restart. Pre-release diagnostics confirmed the bot identity, long-poll
health, zero pending updates, and successful Bridge-to-Baby-Buddy API access.
