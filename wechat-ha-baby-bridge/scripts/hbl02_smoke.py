#!/usr/bin/env python3
"""Black-box smoke checks for the HBL-02 local integration profile."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

BABY_BUDDY_URL = os.getenv("HBL02_BABY_BUDDY_URL", "http://127.0.0.1:18000")
BRIDGE_URL = os.getenv("HBL02_BRIDGE_URL", "http://127.0.0.1:18080")
BABY_BUDDY_TOKEN = os.getenv("HBL02_BABY_BUDDY_TOKEN", "hbl02-babybuddy-local-token-0000000000")
FAKE_CHANNEL_TOKEN = os.getenv("HBL02_FAKE_CHANNEL_TOKEN", "hbl02-fake-channel-local-token")
RUN_ID = os.getenv("HBL02_RUN_ID", uuid.uuid4().hex)
SENDER = "hbl02-caregiver"


def request(
    method: str,
    url: str,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    expected: int = 200,
    timeout: float = 5,
) -> tuple[int, Any]:
    payload = json.dumps(body).encode() if body is not None else None
    merged_headers = {"Content-Type": "application/json", **(headers or {})}
    try:
        response = urllib.request.urlopen(
            urllib.request.Request(url, data=payload, headers=merged_headers, method=method),
            timeout=timeout,
        )
        status = response.status
        raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read()
    if status != expected:
        raise AssertionError(f"{method} {url} returned {status}, expected {expected}: {raw!r}")
    if not raw:
        decoded: Any = None
    else:
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            decoded = raw.decode(errors="replace")
    return status, decoded


def wait_ready(url: str, *, timeout_seconds: int = 90) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            request("GET", url, timeout=2)
            return
        except (AssertionError, OSError):
            time.sleep(1)
    raise AssertionError(f"service did not become ready: {url}")


def baby_headers(token: str = BABY_BUDDY_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Token {token}"}


def fake_message(message_id: str, text: str) -> list[str]:
    _, payload = request(
        "POST",
        f"{BRIDGE_URL}/api/dev/fake-message",
        body={"message_id": message_id, "sender_id": SENDER, "text": text},
        headers={"X-Fake-Channel-Token": FAKE_CHANNEL_TOKEN},
    )
    replies = payload["replies"]
    if not isinstance(replies, list) or not all(isinstance(item, str) for item in replies):
        raise AssertionError(f"invalid fake-channel response: {payload!r}")
    return replies


def feedings() -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"child": 1, "limit": 100, "ordering": "-end"})
    _, payload = request(
        "GET",
        f"{BABY_BUDDY_URL}/api/feedings/?{query}",
        headers=baby_headers(),
    )
    rows = payload.get("results")
    if not isinstance(rows, list):
        raise AssertionError(f"Baby Buddy list schema changed: {payload!r}")
    return rows


def delete_feeding(feeding_id: int) -> None:
    request(
        "DELETE",
        f"{BABY_BUDDY_URL}/api/feedings/{feeding_id}/",
        headers=baby_headers(),
        expected=204,
    )


def assert_contract() -> None:
    request("GET", f"{BRIDGE_URL}/health")
    request("GET", f"{BRIDGE_URL}/ready")
    request(
        "GET",
        f"{BABY_BUDDY_URL}/api/feedings/",
        headers=baby_headers("invalid-hbl02-token"),
        expected=403,
    )
    _, options = request(
        "OPTIONS",
        f"{BABY_BUDDY_URL}/api/feedings/",
        headers=baby_headers(),
    )
    if "amount_unit" not in options.get("actions", {}).get("POST", {}):
        raise AssertionError("Baby Buddy POST schema does not expose amount_unit")
    router_revision()


def router_revision() -> int:
    wait_ready(f"{BRIDGE_URL}/ready")
    _, payload = request("GET", f"{BRIDGE_URL}/api/router-config/status")
    revision = payload.get("revision")
    source = payload.get("source")
    if not isinstance(revision, int) or revision < 1:
        raise AssertionError(f"Bridge did not load a published router revision: {payload!r}")
    if source not in {"published", "last-known-good"}:
        raise AssertionError(f"Bridge router config source is invalid: {payload!r}")
    return revision


def assert_router_lkg(expected_revision: int) -> None:
    wait_ready(f"{BRIDGE_URL}/ready")
    _, payload = request("GET", f"{BRIDGE_URL}/api/router-config/status")
    if payload.get("revision") != expected_revision:
        raise AssertionError(f"last-known-good revision changed: {payload!r}")
    if payload.get("source") != "last-known-good":
        raise AssertionError(f"Bridge did not use last-known-good: {payload!r}")
    print(f"HBL03_ROUTER_LKG=ok revision={expected_revision}")


def cleanup_feeding(feeding_id: int) -> None:
    if any(int(row["id"]) == feeding_id for row in feedings()):
        delete_feeding(feeding_id)


def write_once_and_cleanup(amount: int, run_id: str) -> None:
    before = {int(row["id"]) for row in feedings()}
    message_id = f"hbl02-{run_id}"
    replies = fake_message(message_id, f"奶{amount}")
    if not any("已记录" in reply and f"{amount}mL" in reply for reply in replies):
        raise AssertionError(f"Bridge did not acknowledge a successful write: {replies!r}")
    duplicate_replies = fake_message(message_id, f"奶{amount}")
    if duplicate_replies:
        raise AssertionError(f"duplicate message produced a reply: {duplicate_replies!r}")

    after_rows = feedings()
    created = [row for row in after_rows if int(row["id"]) not in before]
    if len(created) != 1:
        raise AssertionError(f"expected exactly one new feeding, got {len(created)}")
    row = created[0]
    if float(row.get("amount", 0)) != amount or row.get("amount_unit") != "ml":
        raise AssertionError(f"feeding contract mismatch: {row!r}")
    delete_feeding(int(row["id"]))
    if {int(row["id"]) for row in feedings()} != before:
        raise AssertionError("temporary feeding cleanup did not restore the baseline")


def baseline() -> None:
    wait_ready(f"{BABY_BUDDY_URL}/login/")
    wait_ready(f"{BRIDGE_URL}/ready")
    assert_contract()
    bind_replies = fake_message(f"hbl02-bind-{uuid.uuid4().hex}", "绑定")
    if bind_replies != ["绑定成功。"]:
        raise AssertionError(f"binding failed: {bind_replies!r}")
    query_replies = fake_message(f"hbl02-query-{uuid.uuid4().hex}", "今天奶量")
    if not any("今天奶量" in reply for reply in query_replies):
        raise AssertionError(f"real Baby Buddy query failed: {query_replies!r}")
    write_once_and_cleanup(150, uuid.uuid4().hex)
    print("HBL02_BASELINE=ok")


def offline() -> None:
    replies = fake_message(f"hbl02-offline-{uuid.uuid4().hex}", "奶140")
    if not any("记录失败" in reply for reply in replies):
        raise AssertionError(f"offline write did not return an explicit failure: {replies!r}")
    if any("已记录" in reply for reply in replies):
        raise AssertionError(f"offline write returned a false success: {replies!r}")
    print("HBL02_OFFLINE=ok")


def recovered() -> None:
    wait_ready(f"{BABY_BUDDY_URL}/login/")
    wait_ready(f"{BRIDGE_URL}/ready")
    write_once_and_cleanup(130, uuid.uuid4().hex)
    print("HBL02_RECOVERY=ok")


def durable_write() -> None:
    before = {int(row["id"]) for row in feedings()}
    replies = fake_message(f"hbl02-durable-{RUN_ID}", "奶160")
    if not any("已记录" in reply and "160mL" in reply for reply in replies):
        raise AssertionError(f"durable write failed: {replies!r}")
    created = [row for row in feedings() if int(row["id"]) not in before]
    if len(created) != 1:
        raise AssertionError(f"expected one durable test row, got {len(created)}")
    print(f"HBL02_DURABLE_WRITE={int(created[0]['id'])}")


def durable_repeat(feeding_id: int) -> None:
    wait_ready(f"{BRIDGE_URL}/ready")
    replies = fake_message(f"hbl02-durable-{RUN_ID}", "奶160")
    if not any("重复请求已忽略" in reply for reply in replies):
        raise AssertionError(f"durable duplicate was not rejected: {replies!r}")
    matching = [row for row in feedings() if int(row["id"]) == feeding_id]
    if len(matching) != 1:
        raise AssertionError("durable duplicate changed the Baby Buddy record count")
    delete_feeding(feeding_id)
    print("HBL02_DURABLE_IDEMPOTENCY=ok")


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    if mode == "router-revision":
        print(router_revision())
        return
    if mode == "cleanup-feeding":
        cleanup_feeding(int(sys.argv[2]))
        return
    if mode == "router-lkg":
        assert_router_lkg(int(sys.argv[2]))
        return
    if mode == "durable-repeat":
        durable_repeat(int(sys.argv[2]))
        return
    {
        "baseline": baseline,
        "offline": offline,
        "recovered": recovered,
        "durable-write": durable_write,
    }[mode]()


if __name__ == "__main__":
    main()
