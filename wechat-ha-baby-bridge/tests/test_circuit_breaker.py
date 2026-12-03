import pytest

from weixin_ha_bridge.application.circuit_breaker import CircuitBreaker, CircuitOpenError


@pytest.mark.anyio
async def test_circuit_opens_after_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=2)

    async def fail() -> None:
        raise RuntimeError("down")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await breaker.call(fail)
    with pytest.raises(CircuitOpenError):
        await breaker.call(fail)
