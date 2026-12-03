# HBL-02 local integration

This profile runs a real Baby Buddy API and the Bridge together while retaining
the in-memory Fake message transport. It is isolated from NAS production and uses
only fixed, explicitly non-production credentials.

## Lifecycle

From the repository root:

```sh
make hbl02-up
make hbl02-smoke
make hbl02-stop
make hbl02-clean
```

`hbl02-up` builds the pinned Baby Buddy and Bridge images, starts both SQLite
services, waits for Baby Buddy, seeds one integration user/child/API token, and
then waits for Bridge readiness. The host endpoints are:

- Baby Buddy: `http://127.0.0.1:18000`
- Bridge: `http://127.0.0.1:18080`

`hbl02-smoke` verifies health/readiness, a real Baby Buddy query, a 150 ml write,
durable duplicate suppression across a Bridge restart, API authentication failure, the explicit
`amount_unit` schema, controlled timeout/schema-change mappings, Baby Buddy
outage behavior, and recovery without clearing either SQLite volume. Temporary
feeding records are deleted after verification. It also seeds a default
published router revision and verifies that Bridge loads the same revision after
restart.

`hbl02-stop` preserves both volumes. `hbl02-clean` removes the containers,
network, and the two HBL-02-only volumes so the 15-minute clean-start criterion
can be retested.

## Safety boundary

The Fake ingress endpoint exists only when all of these are true:

- Bridge runs in `development` mode.
- `BRIDGE_MESSAGE_CHANNEL=fake`.
- `BRIDGE_FAKE_CHANNEL_INGRESS_TOKEN` is configured and supplied by the caller.

It returns 404 in production mode. The profile binds both host ports to
`127.0.0.1` and does not read NAS, production Baby Buddy, Home Assistant, or real
message-channel credentials.
