# HBL-04 routing and Agent provider extension protocol

HBL-04 turns the HBL-03 allowlists into explicit Bridge-side contracts without
moving provider selection into deterministic routing.

## Stable contracts

The contracts live in `weixin_ha_bridge.domain.extensions`:

| Contract | Required behavior | Registered capabilities |
| --- | --- | --- |
| `MessageChannelAdapter` | send private text; polling adapters may also receive | `message.send`, `message.receive` |
| `RouteEngine` | return a `RouteDecision` without network or Agent calls | `route.deterministic` |
| `BabyDataProvider` | allowlisted Baby Buddy reads and append-only writes | `baby.read`, `baby.write` |
| `AgentProvider` | answer complex questions from minimized context | `agent.ask` |

The registry rejects unknown capability names and adapters that do not implement
the contract for their declared kind. Its read-only health snapshot is available
at:

```text
GET /api/extensions/status
```

Health values are `healthy`, `degraded`, `offline`, or `disabled`. They are
diagnostic only: an Agent provider marked offline never makes deterministic
queries or Baby Buddy records unavailable.

## Agent selection

`BRIDGE_AGENT_PROVIDER` accepts `disabled`, `antigravity`, `openclaw`, or
`hermes`. The three enabled providers use the narrow authenticated `/ask`
contract and receive only the context assembled by Bridge. A selected provider
without a URL or token is registered as offline; Bridge continues serving simple
queries and records.

Baby Buddy's versioned router schema accepts the same optional provider names.
The deterministic `RouteEngine` always runs first. Only a decision of
`complex/agent_question` reaches the selected `AgentProvider`.

## Adding a provider

Implement `AgentProvider`, declare only capabilities from the catalog, register
the adapter with its initial health, and run the shared provider contract tests.
No deterministic router changes are needed. Unknown capabilities fail closed.
