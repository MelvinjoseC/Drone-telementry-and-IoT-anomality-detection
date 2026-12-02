"""
resilience.py
─────────────────────────────────────────────────────────────────────────────
Resilience Patterns: Distributed Circuit Breaker & Token Bucket Rate Limiter.

Protects IoT ingestion infrastructure against:
1. Cascading service failures via Circuit Breaker (Closed, Open, Half-Open).
2. Volumetric DDoS attacks and rogue device broadcast storms via Token Bucket.
─────────────────────────────────────────────────────────────────────────────
"""

import threading
import time
from enum import Enum
from typing import Any, Callable, Dict, Tuple


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreakerOpenException(Exception):
    """Raised when an operation is attempted while circuit breaker is in OPEN state."""

    pass


class CircuitBreaker:
    """
    State machine for isolating downstream dependency failures.
    Transitions:
    - CLOSED -> OPEN when failure_count >= failure_threshold
    - OPEN -> HALF_OPEN after recovery_timeout_sec has elapsed
    - HALF_OPEN -> CLOSED when consecutive_successes >= success_threshold
    - HALF_OPEN -> OPEN immediately on any failure
    """

    def __init__(
        self,
        name: str = "default_service",
        failure_threshold: int = 5,
        recovery_timeout_sec: float = 10.0,
        success_threshold: int = 2,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout_sec = recovery_timeout_sec
        self.success_threshold = success_threshold

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.consecutive_successes = 0
        self.last_state_change = time.time()
        self._lock = threading.Lock()

    def call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute callable protected by the circuit breaker."""
        with self._lock:
            now = time.time()
            if self.state == CircuitState.OPEN:
                if now - self.last_state_change >= self.recovery_timeout_sec:
                    self.state = CircuitState.HALF_OPEN
                    self.consecutive_successes = 0
                    self.last_state_change = now
                else:
                    raise CircuitBreakerOpenException(
                        f"Circuit '{self.name}' is OPEN. Failing fast to protect downstream services."
                    )

        try:
            result = func(*args, **kwargs)
        except Exception:
            with self._lock:
                self.failure_count += 1
                if self.state in [CircuitState.CLOSED, CircuitState.HALF_OPEN]:
                    if (
                        self.state == CircuitState.HALF_OPEN
                        or self.failure_count >= self.failure_threshold
                    ):
                        self.state = CircuitState.OPEN
                        self.last_state_change = time.time()
            raise

        with self._lock:
            if self.state == CircuitState.HALF_OPEN:
                self.consecutive_successes += 1
                if self.consecutive_successes >= self.success_threshold:
                    self.state = CircuitState.CLOSED
                    self.failure_count = 0
                    self.last_state_change = time.time()
            elif self.state == CircuitState.CLOSED:
                self.failure_count = 0

        return result


class TokenBucketRateLimiter:
    """
    High-Throughput Token Bucket Rate Limiter.
    Allows bursts up to bucket capacity and continuously refills tokens at rate_per_sec.
    """

    def __init__(self, capacity: float = 100.0, refill_rate_per_sec: float = 50.0) -> None:
        self.capacity = capacity
        self.refill_rate = refill_rate_per_sec
        self.buckets: Dict[str, Tuple[float, float]] = {}  # key -> (tokens, last_refill_timestamp)
        self._lock = threading.Lock()

    def acquire(self, key: str, tokens: float = 1.0) -> bool:
        """Attempt to consume tokens. Returns True if accepted, False if rate-limited."""
        with self._lock:
            now = time.time()
            current_tokens, last_refill = self.buckets.get(key, (self.capacity, now))

            # Calculate refilled tokens based on delta time
            elapsed = max(0.0, now - last_refill)
            refilled = min(self.capacity, current_tokens + (elapsed * self.refill_rate))

            if refilled >= tokens:
                self.buckets[key] = (refilled - tokens, now)
                return True
            else:
                self.buckets[key] = (refilled, now)
                return False

    def reset(self) -> None:
        with self._lock:
            self.buckets.clear()
