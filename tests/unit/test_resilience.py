"""
test_resilience.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Circuit Breaker and Token Bucket Rate Limiter.
─────────────────────────────────────────────────────────────────────────────
"""

import asyncio
import os
import sys
import time
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
gateway_dir = os.path.join(root_dir, "services", "api_gateway")
for p in [root_dir, gateway_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from resilience import (
    CircuitBreaker,
    CircuitBreakerOpenException,
    CircuitState,
    TokenBucketRateLimiter,
)


class TestResilience(unittest.TestCase):

    def test_circuit_breaker_normal_execution(self):
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout_sec=0.2)
        res = cb.call(lambda x: x * 2, 21)
        self.assertEqual(res, 42)
        self.assertEqual(cb.state, CircuitState.CLOSED)

    def test_circuit_breaker_trips_to_open_on_failures(self):
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout_sec=0.2)

        def failing():
            raise RuntimeError("downstream failure")

        for _ in range(3):
            with self.assertRaises(RuntimeError):
                cb.call(failing)

        self.assertEqual(cb.state, CircuitState.OPEN)

        # Subsequent call fails immediately with CircuitBreakerOpenException
        with self.assertRaises(CircuitBreakerOpenException):
            cb.call(lambda: "should not run")

    def test_circuit_breaker_half_open_recovery(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout_sec=0.1, success_threshold=2)

        def failing():
            raise RuntimeError("error")

        for _ in range(2):
            with self.assertRaises(RuntimeError):
                cb.call(failing)

        self.assertEqual(cb.state, CircuitState.OPEN)
        time.sleep(0.12)  # Wait for recovery timeout

        # Successful calls should move it from HALF_OPEN to CLOSED
        res1 = cb.call(lambda: "probe_1")
        self.assertEqual(res1, "probe_1")

        res2 = cb.call(lambda: "probe_2")
        self.assertEqual(res2, "probe_2")
        self.assertEqual(cb.state, CircuitState.CLOSED)

    def test_token_bucket_rate_limiter(self):
        limiter = TokenBucketRateLimiter(capacity=3.0, refill_rate_per_sec=10.0)
        key = "device-123"

        # First 3 tokens should succeed
        self.assertTrue(limiter.acquire(key, 1.0))
        self.assertTrue(limiter.acquire(key, 1.0))
        self.assertTrue(limiter.acquire(key, 1.0))

        # 4th token exceeds burst capacity immediately
        self.assertFalse(limiter.acquire(key, 1.0))

        # Wait 0.2s for refill (refill_rate=10 -> +2 tokens)
        time.sleep(0.2)
        self.assertTrue(limiter.acquire(key, 1.0))

    def test_token_bucket_eviction_and_retry_after(self):
        limiter = TokenBucketRateLimiter(capacity=1.0, refill_rate_per_sec=2.0, max_buckets=3)
        for i in range(5):
            limiter.acquire(f"dev-{i}", 1.0)
        self.assertEqual(len(limiter.buckets), 3)
        self.assertFalse(limiter.acquire("dev-4", 1.0))
        self.assertGreater(limiter.retry_after_seconds("dev-4", 1.0), 0.0)

    def test_async_circuit_breaker_and_half_open_reopen(self):
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout_sec=0.05, success_threshold=1)

        async def fail_coro():
            raise ValueError("async boom")

        async def ok_coro():
            return "ok"

        with self.assertRaises(ValueError):
            asyncio.run(cb.acall(fail_coro))
        self.assertEqual(cb.state, CircuitState.OPEN)

        time.sleep(0.06)
        # Failing in HALF_OPEN must immediately re-open the circuit
        with self.assertRaises(ValueError):
            asyncio.run(cb.acall(fail_coro))
        self.assertEqual(cb.state, CircuitState.OPEN)

        time.sleep(0.06)
        self.assertEqual(asyncio.run(cb.acall(ok_coro)), "ok")
        self.assertEqual(cb.state, CircuitState.CLOSED)


if __name__ == "__main__":
    unittest.main()
