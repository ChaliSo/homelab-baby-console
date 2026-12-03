#!/bin/sh
# Default UAT gate: no real Baby Buddy write, WeChat send, QR login, or Agent invocation.
set -eu

PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BRIDGE_URL=${UAT_BRIDGE_URL:-http://127.0.0.1:8080}
AGENT_URL=${UAT_AGENT_URL:-http://127.0.0.1:8081}

check() {
  name=$1
  url=$2
  code=$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 5 "$url" || true)
  if [ "$code" = "200" ]; then
    printf 'PASS %s\n' "$name"
  else
    printf 'FAIL %s (HTTP %s)\n' "$name" "$code"
    return 1
  fi
}

cd "$PROJECT_ROOT"
uv run pytest
check bridge-health "$BRIDGE_URL/health"
check bridge-ready "$BRIDGE_URL/ready"
check agent-health "$AGENT_URL/health"
printf '%s\n' 'UAT automated safety gate passed. Complete the human checklist in docs/family-uat-plan.md before Go.'
