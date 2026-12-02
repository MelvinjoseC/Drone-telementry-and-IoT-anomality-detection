"""
timeseries_aggregator.py
─────────────────────────────────────────────────────────────────────────────
Real-Time Time-Series Downsampling & Rollup Aggregation Engine.

Provides:
1. Windowed rollups (1s, 1m, 1h) computing summary stats (min, max, mean, stddev)
2. Largest Triangle Three Buckets (LTTB) algorithm for downsampling visual charts
   while preserving critical physical peaks, valleys, and transient spikes.
─────────────────────────────────────────────────────────────────────────────
"""

import math
from collections import defaultdict
from typing import Any, Dict, List, Tuple


class TimeSeriesAggregator:
    """
    Time-Series aggregation and LTTB downsampling utility for telemetry streams.
    """

    @staticmethod
    def lttb_downsample(
        data: List[Tuple[float, float]], threshold: int
    ) -> List[Tuple[float, float]]:
        """
        Largest Triangle Three Buckets (LTTB) downsampling algorithm.
        data: list of (x, y) tuples (e.g., timestamp, metric_value) sorted by x.
        threshold: target number of points (must be >= 3 and < len(data)).
        """
        n = len(data)
        if threshold >= n or threshold <= 2:
            return list(data)

        sampled: List[Tuple[float, float]] = []
        # Bucket size. Leave room for start and end data points
        bucket_size = (n - 2) / (threshold - 2)

        # First point always added
        sampled.append(data[0])
        a = 0  # Index of previously selected point

        for i in range(threshold - 2):
            # Calculate bucket boundaries
            range_start = int(math.floor((i + 0) * bucket_size)) + 1
            range_end = int(math.floor((i + 1) * bucket_size)) + 1

            next_start = int(math.floor((i + 1) * bucket_size)) + 1
            next_end = min(int(math.floor((i + 2) * bucket_size)) + 1, n)

            # Calculate average point for the next bucket (Point C)
            avg_x = 0.0
            avg_y = 0.0
            next_len = next_end - next_start
            if next_len > 0:
                for idx in range(next_start, next_end):
                    avg_x += data[idx][0]
                    avg_y += data[idx][1]
                avg_x /= next_len
                avg_y /= next_len
            else:
                avg_x, avg_y = data[-1][0], data[-1][1]

            # Find point in current bucket that maximizes triangle area (Point B)
            point_a_x, point_a_y = data[a][0], data[a][1]
            max_area = -1.0
            best_idx = range_start

            for idx in range(range_start, range_end):
                curr_x, curr_y = data[idx][0], data[idx][1]
                # Area of triangle formed by A, B, C: 0.5 * |(Ax - Cx)(By - Ay) - (Ax - Bx)(Cy - Ay)|
                area = (
                    abs(
                        (point_a_x - avg_x) * (curr_y - point_a_y)
                        - (point_a_x - curr_x) * (avg_y - point_a_y)
                    )
                    * 0.5
                )
                if area > max_area:
                    max_area = area
                    best_idx = idx

            sampled.append(data[best_idx])
            a = best_idx

        # Last point always added
        sampled.append(data[-1])
        return sampled

    @staticmethod
    def compute_summary_stats(values: List[float]) -> Dict[str, float]:
        """Compute statistical rollups: count, mean, min, max, variance, stddev."""
        if not values:
            return {"count": 0, "mean": 0.0, "min": 0.0, "max": 0.0, "stddev": 0.0}

        n = len(values)
        mean_val = sum(values) / n
        min_val = min(values)
        max_val = max(values)
        variance = sum((x - mean_val) ** 2 for x in values) / n if n > 1 else 0.0
        stddev = math.sqrt(variance)

        return {
            "count": float(n),
            "mean": round(mean_val, 3),
            "min": round(min_val, 3),
            "max": round(max_val, 3),
            "stddev": round(stddev, 3),
        }

    @classmethod
    def rollup_by_window(
        cls, data: List[Tuple[float, float]], window_seconds: float = 60.0
    ) -> List[Dict[str, Any]]:
        """
        Group (timestamp_sec, value) points into tumbling time buckets
        and compute summary statistics per window.
        """
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        buckets: Dict[float, List[float]] = defaultdict(list)
        for ts, val in data:
            bucket_start = math.floor(ts / window_seconds) * window_seconds
            buckets[bucket_start].append(val)

        rollups: List[Dict[str, Any]] = []
        for bucket_start in sorted(buckets.keys()):
            stats = cls.compute_summary_stats(buckets[bucket_start])
            rollups.append(
                {
                    "window_start": bucket_start,
                    "window_end": bucket_start + window_seconds,
                    **stats,
                }
            )
        return rollups
