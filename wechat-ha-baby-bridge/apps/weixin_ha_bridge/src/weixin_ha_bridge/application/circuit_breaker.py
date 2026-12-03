from collections.abc import Awaitable, Callable
from time import monotonic
from typing import TypeVar

T = TypeVar("T")


class CircuitOpenError(Exception):
    pass


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 3,
        reset_seconds: float = 60,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self.clock = clock
        self.failures = 0
        self.opened_at: float | None = None

    async def call(self, operation: Callable[[], Awaitable[T]]) -> T:
        if self.opened_at is not None and self.clock() - self.opened_at < self.reset_seconds:
            raise CircuitOpenError("agent circuit is open")
        if self.opened_at is not None:
            self.opened_at = None
            self.failures = 0
        try:
            result = await operation()
        except Exception:
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = self.clock()
            raise
        self.failures = 0
        return result
