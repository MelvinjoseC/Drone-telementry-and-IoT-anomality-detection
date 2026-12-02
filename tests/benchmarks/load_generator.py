"""
load_generator.py
─────────────────────────────────────────────────────────────────────────────
High-Throughput Asynchronous Telemetry Load Generator and Benchmark Harness.

Simulates concurrent drone fleets streaming 50Hz telemetry frames to evaluate:
1. Requests Per Second (RPS) throughput
2. Latency percentiles: P50, P90, P95, P99
3. Error rates and circuit breaker response under load
─────────────────────────────────────────────────────────────────────────────
"""

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List


@dataclass
class BenchmarkReport:
    total_requests: int
    successful_requests: int
    failed_requests: int
    duration_seconds: float
    requests_per_second: float
    p50_latency_ms: float
    p90_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float


class AsyncTelemetryLoadGenerator:
    """Simulates high-concurrency asynchronous telemetry ingestion."""

    def __init__(self, concurrency: int = 50, total_requests: int = 500) -> None:
        self.concurrency = concurrency
        self.total_requests = total_requests

    async def run_benchmark(self, request_fn: Callable[[], Any]) -> BenchmarkReport:
        semaphore = asyncio.Semaphore(self.concurrency)
        latencies: List[float] = []
        success_count = 0
        failure_count = 0

        async def worker():
            nonlocal success_count, failure_count
            async with semaphore:
                start = time.perf_counter()
                try:
                    res = request_fn()
                    if asyncio.iscoroutine(res):
                        await res
                    success_count += 1
                except Exception:
                    failure_count += 1
                finally:
                    elapsed = (time.perf_counter() - start) * 1000.0  # ms
                    latencies.append(elapsed)

        overall_start = time.perf_counter()
        tasks = [asyncio.create_task(worker()) for _ in range(self.total_requests)]
        await asyncio.gather(*tasks)
        overall_duration = time.perf_counter() - overall_start

        latencies.sort()
        n = len(latencies)

        def percentile(p: float) -> float:
            if not latencies:
                return 0.0
            idx = int(p * n)
            return round(latencies[min(idx, n - 1)], 2)

        rps = round(self.total_requests / overall_duration, 1) if overall_duration > 0 else 0.0

        return BenchmarkReport(
            total_requests=self.total_requests,
            successful_requests=success_count,
            failed_requests=failure_count,
            duration_seconds=round(overall_duration, 3),
            requests_per_second=rps,
            p50_latency_ms=percentile(0.50),
            p90_latency_ms=percentile(0.90),
            p95_latency_ms=percentile(0.95),
            p99_latency_ms=percentile(0.99),
        )
