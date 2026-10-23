"""
test_ai_and_ekf_comprehensive.py
─────────────────────────────────────────────────────────────────────────────
Comprehensive Edge-Case Test Suite for AI Engines, EKF Fusion, and Geometry.
─────────────────────────────────────────────────────────────────────────────
"""

import math
import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")
iot_engine_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "engine")

for p in [root_dir, drone_engine_dir, iot_engine_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from anomaly_detector import IsolationForestAnomalyDetector
from flight_anomaly_detector import PolygonGeofence
from kalman_filter import DroneExtendedKalmanFilter


class TestAIEKFComprehensive(unittest.TestCase):

    def test_isolation_forest_stability_across_repeated_queries(self):
        detector = IsolationForestAnomalyDetector(n_trees=25, anomaly_threshold=0.55)
        # Normal baseline
        nominal = {"temperature": 25.0, "humidity": 50.0, "pressure": 1013.25}
        for _ in range(25):
            res = detector.evaluate("stable-sensor", nominal)
            self.assertIsNone(res)

        # Clear anomaly
        anomaly = {"temperature": 95.0, "humidity": 1.0, "pressure": 700.0}
        res_anom = detector.evaluate("stable-sensor", anomaly)
        self.assertIsNotNone(res_anom)
        self.assertGreater(res_anom.score, 0.55)

    def test_ekf_long_term_dead_reckoning_continuity(self):
        ekf = DroneExtendedKalmanFilter(origin_lat=37.7749, origin_lon=-122.4194)
        # Initialize with GPS fix
        ekf.update_gps(lat=37.7749, lon=-122.4194, alt=20.0)

        # Simulate 20 steps of GPS denial (IMU dead reckoning only)
        for _ in range(20):
            # Forward thrust 2 m/s^2 along body X axis
            ekf.predict(ax=2.0, ay=0.0, az=0.0, p=0.0, q=0.0, r=0.0, dt=0.1)

        state = ekf.get_estimated_state()
        # Velocity and displacement should smoothly accumulate
        self.assertGreater(state.vx, 1.0)
        self.assertGreater(state.x, 0.5)
        # Uncertainty should increase during GPS outage
        self.assertGreater(state.uncertainty_norm, 1.0)

    def test_concave_polygon_geofence_complex_shape(self):
        # L-shaped polygon (non-convex)
        l_shape = PolygonGeofence(
            name="L-Shaped-Zone",
            vertices=[
                (0.0, 0.0),
                (0.0, 2.0),
                (1.0, 2.0),
                (1.0, 1.0),
                (2.0, 1.0),
                (2.0, 0.0),
            ],
            min_altitude_m=0.0,
            max_altitude_m=100.0,
            is_keep_out=False,
        )

        # Point inside the base of L
        inside_1 = l_shape.contains_point_2d(0.5, 0.5)
        self.assertTrue(inside_1)

        # Point inside the upper branch of L
        inside_2 = l_shape.contains_point_2d(0.5, 1.5)
        self.assertTrue(inside_2)

        # Point in the cut-out corner (outside L)
        outside_corner = l_shape.contains_point_2d(1.5, 1.5)
        self.assertFalse(outside_corner)


if __name__ == "__main__":
    unittest.main()
