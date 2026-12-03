#!/usr/bin/env python3
"""Executable adapter contracts for failure modes that need controlled responses."""

from __future__ import annotations

import asyncio

import httpx

from weixin_ha_bridge.adapters.baby_buddy import HttpBabyBuddyClient
from weixin_ha_bridge.domain.baby_buddy import (
    BabyBuddySchemaError,
    BabyBuddyUnauthorized,
    BabyBuddyUnavailable,
)


async def expect(
    response: httpx.Response | Exception,
    expected: type[Exception],
) -> None:
    client = HttpBabyBuddyClient("http://babybuddy.invalid", "test", 1, 0.1)
    await client._client.aclose()

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        if isinstance(response, Exception):
            raise response
        return response

    client._client = httpx.AsyncClient(
        base_url="http://babybuddy.invalid/",
        transport=httpx.MockTransport(handler),
        timeout=0.1,
    )
    try:
        try:
            await client.today_feedings(request_id=f"hbl02-{expected.__name__}")
        except expected:
            return
        raise AssertionError(f"{expected.__name__} was not raised")
    finally:
        await client.aclose()


async def main() -> None:
    await expect(httpx.Response(401), BabyBuddyUnauthorized)
    await expect(httpx.ReadTimeout("controlled timeout"), BabyBuddyUnavailable)
    await expect(httpx.Response(200, json={"unexpected": []}), BabyBuddySchemaError)
    print("HBL02_ADAPTER_CONTRACTS=ok")


if __name__ == "__main__":
    asyncio.run(main())
