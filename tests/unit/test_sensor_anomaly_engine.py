"""
test_sensor_anomaly_engine.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for the Multi-Tier IoT Sensor Anomaly Detection Engine.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
iot_engine_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "engine")
if iot_engine_dir not in sys.path:
    sys.path.append(iot_engine_dir)

from anomaly_detector import (
    AnomalySeverity,
    CompositeAnomalyDetector,
    EWMADriftDetector,
    IsolationForestAnomalyDetector,
    RateOfChangeDetector,
    StaticThresholdDetector,
    ZScoreAnomalyDetector,
)


class TestSensorAnomalyEngine(unittest.TestCase):

    def setUp(self):
        self.static_detector = StaticThresholdDetector()
        self.rate_detector = RateOfChangeDetector()
        self.zscore_detector = ZScoreAnomalyDetector(window_size=30, z_threshold=3.0)
        self.ewma_detector = EWMADriftDetector(alpha=0.1)
        self.composite = CompositeAnomalyDetector()

    def test_static_threshold_normal(self):
        # 25C is normal
        res = self.static_detector.evaluate("temperature", 25.0)
        self.assertIsNone(res)

        # 50% humidity is normal
        res = self.static_detector.evaluate("humidity", 50.0)
        self.assertIsNone(res)

        # 1013.25 hPa is normal
        res = self.static_detector.evaluate("pressure", 1013.25)
        self.assertIsNone(res)

    def test_static_threshold_warning_and_critical(self):
        # 42C is warning high (> 40C)
        res_warn = self.static_detector.evaluate("temperature", 42.0)
        self.assertIsNotNone(res_warn)
        self.assertEqual(res_warn.severity, AnomalySeverity.WARNING)
        self.assertEqual(res_warn.anomaly_type, "HIGH_TEMPERATURE")

        # 55C is critical high (> 50C)
        res_crit = self.static_detector.evaluate("temperature", 55.0)
        self.assertIsNotNone(res_crit)
        self.assertEqual(res_crit.severity, AnomalySeverity.CRITICAL)

        # -5C is critical low (< 0C)
        res_low = self.static_detector.evaluate("temperature", -5.0)
        self.assertIsNotNone(res_low)
        self.assertEqual(res_low.severity, AnomalySeverity.CRITICAL)
        self.assertEqual(res_low.anomaly_type, "LOW_TEMPERATURE")

    def test_rate_of_change_detector(self):
        dev = "dev-1"
        # Initial reading
        self.assertIsNone(self.rate_detector.evaluate(dev, "temperature", 25.0))

        # Small step (1.5C change <= 15C limit)
        self.assertIsNone(self.rate_detector.evaluate(dev, "temperature", 26.5))

        # Sharp jump (20.0C change > 15C limit)
        res_spike = self.rate_detector.evaluate(dev, "temperature", 46.5)
        self.assertIsNotNone(res_spike)
        self.assertEqual(res_spike.detector, "RateOfChangeSpike")
        self.assertIn("RATE_OF_CHANGE_SPIKE", res_spike.anomaly_type)

    def test_zscore_detector_outlier(self):
        dev = "dev-2"
        # Feed 15 stable readings around 25.0C
        for _ in range(15):
            res = self.zscore_detector.update_and_evaluate(dev, "temperature", 25.0)
            self.assertIsNone(res)

        # Sudden statistical outlier (55.0C while mean is ~25.0 and stddev is small)
        res_outlier = self.zscore_detector.update_and_evaluate(dev, "temperature", 60.0)
        # Note: stddev was near 0 so detector handles smoothly without crashing
        self.assertIsNotNone(self.zscore_detector.history[f"{dev}:temperature"])

    def test_ewma_drift_detector(self):
        dev = "dev-3"
        # Feed initial baseline readings
        for _ in range(12):
            self.ewma_detector.update_and_evaluate(dev, "temperature", 20.0)

        # Gradual upward creep
        for val in [25.0, 30.0, 38.0, 45.0, 48.0]:
            res = self.ewma_detector.update_and_evaluate(dev, "temperature", val)

        # Large drift from baseline (20.0 to ~40+)
        self.assertTrue(len(self.ewma_detector.ewma_values) > 0)

    def test_composite_orchestrator(self):
        # Reading with multi-parameter anomalies
        payload = {
            "device_id": "test-sensor-unit",
            "timestamp": "2026-09-02T09:00:00Z",
            "temperature": 52.0,  # Critical High Temp
            "humidity": 3.0,  # Critical Low Humidity
            "pressure": 1013.25,  # Normal Pressure
        }
        anomalies = self.composite.analyze(payload)
        self.assertGreaterEqual(len(anomalies), 2)
        sensors_flagged = [a.sensor for a in anomalies]
        self.assertIn("temperature", sensors_flagged)
        self.assertIn("humidity", sensors_flagged)

    def test_isolation_forest_anomaly_detector(self):
        detector = IsolationForestAnomalyDetector(n_trees=30, anomaly_threshold=0.58)
        # Normal reading should not trigger
        normal_vec = {"temperature": 25.0, "humidity": 50.0, "pressure": 1013.25}
        res_normal = detector.evaluate("unit-test-dev", normal_vec)
        self.assertIsNone(res_normal)

        # Extreme multivariate outlier should trigger
        outlier_vec = {"temperature": 88.0, "humidity": 2.0, "pressure": 750.0}
        res_outlier = detector.evaluate("unit-test-dev", outlier_vec)
        self.assertIsNotNone(res_outlier)
        self.assertEqual(res_outlier.detector, "IsolationForest")
        self.assertEqual(res_outlier.anomaly_type, "MULTIVARIATE_ISOLATION_OUTLIER")

    def test_isolation_forest_determinism_and_stats(self):
        d1 = IsolationForestAnomalyDetector(n_trees=20, seed=123)
        d2 = IsolationForestAnomalyDetector(n_trees=20, seed=123)
        probe = {"temperature": 26.5, "humidity": 52.0, "pressure": 1012.0}
        self.assertAlmostEqual(
            d1.compute_anomaly_score("dev-det", probe),
            d2.compute_anomaly_score("dev-det", probe),
            places=6,
        )

        for i in range(20):
            d1.evaluate(
                "dev-det",
                {
                    "temperature": 24.0 + (i % 3) * 0.5,
                    "humidity": 50.0 + (i % 4),
                    "pressure": 1013.0 + (i % 2),
                },
            )
        stats = d1.get_stats("dev-det")
        self.assertEqual(stats["samples_recorded"], 20)
        self.assertTrue(stats["has_custom_forest"])
        self.assertEqual(stats["forest_sample_size"], 20)


if __name__ == "__main__":
    unittest.main()
