"""
test_benchmarks.py
─────────────────────────────────────────────────────────────────────────────
High-Throughput Ingestion Benchmark Tests.
─────────────────────────────────────────────────────────────────────────────
"""

import asyncio
import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
benchmarks_dir = os.path.join(root_dir, "tests", "benchmarks")
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")

for p in [root_dir, benchmarks_dir, drone_engine_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from flight_anomaly_detector import CompositeFlightAnomalyDetector
from load_generator import AsyncTelemetryLoadGenerator


class TestBenchmarks(unittest.TestCase):

    def test_composite_anomaly_detector_throughput(self):
        detector = CompositeFlightAnomalyDetector()
        telemetry = {
            "drone_id": "BENCH-001",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "altitude_m": 50.0,
            "speed_kmh": 35.0,
            "vertical_speed_mps": 0.1,
            "pitch_deg": 2.0,
            "roll_deg": -1.0,
            "battery_pct": 90.0,
            "battery_temp_c": 30.0,
        }

        generator = AsyncTelemetryLoadGenerator(concurrency=20, total_requests=200)

        async def run():
            return await generator.run_benchmark(lambda: detector.evaluate(telemetry))

        report = asyncio.run(run())
        self.assertEqual(report.total_requests, 200)
        self.assertEqual(report.failed_requests, 0)
        # Should easily achieve > 500 evaluations/sec in Python
        self.assertGreater(report.requests_per_second, 100.0)
        self.assertLess(report.p95_latency_ms, 50.0)


if __name__ == "__main__":
    unittest.main()
