"""
test_timeseries_aggregator.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for TimeSeriesAggregator and LTTB Downsampling Algorithm.
─────────────────────────────────────────────────────────────────────────────
"""

import math
import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
gateway_dir = os.path.join(root_dir, "services", "api_gateway")
for p in [root_dir, gateway_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from timeseries_aggregator import TimeSeriesAggregator


class TestTimeSeriesAggregator(unittest.TestCase):

    def test_lttb_downsampling_preserves_peaks(self):
        # Generate 100 points with an obvious peak at index 50
        data = [(float(i), math.sin(i * 0.1)) for i in range(100)]
        data[50] = (50.0, 99.0)  # Extreme spike / peak

        # Downsample to 20 points
        downsampled = TimeSeriesAggregator.lttb_downsample(data, threshold=20)

        self.assertEqual(len(downsampled), 20)
        self.assertEqual(downsampled[0], data[0])  # Preserves start
        self.assertEqual(downsampled[-1], data[-1])  # Preserves end

        # Verify the extreme peak was retained
        ys = [p[1] for p in downsampled]
        self.assertIn(99.0, ys)

    def test_summary_stats_calculation(self):
        values = [10.0, 20.0, 30.0, 40.0, 50.0]
        stats = TimeSeriesAggregator.compute_summary_stats(values)

        self.assertEqual(stats["count"], 5)
        self.assertEqual(stats["mean"], 30.0)
        self.assertEqual(stats["min"], 10.0)
        self.assertEqual(stats["max"], 50.0)
        self.assertAlmostEqual(stats["stddev"], 14.142, places=2)

    def test_windowed_rollup_aggregation(self):
        series = [
            (0.0, 10.0),
            (15.0, 20.0),
            (59.0, 30.0),
            (60.0, 100.0),
            (75.0, 120.0),
        ]
        rollups = TimeSeriesAggregator.rollup_by_window(series, window_seconds=60.0)
        self.assertEqual(len(rollups), 2)
        self.assertEqual(rollups[0]["window_start"], 0.0)
        self.assertEqual(rollups[0]["count"], 3.0)
        self.assertEqual(rollups[0]["mean"], 20.0)
        self.assertEqual(rollups[1]["window_start"], 60.0)
        self.assertEqual(rollups[1]["max"], 120.0)

        with self.assertRaises(ValueError):
            TimeSeriesAggregator.rollup_by_window(series, window_seconds=0.0)


if __name__ == "__main__":
    unittest.main()
