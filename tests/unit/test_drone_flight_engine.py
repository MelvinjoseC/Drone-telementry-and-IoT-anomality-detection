"""
test_drone_flight_engine.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for the 6-DoF Drone Dynamics, Fault Injection, and Safety Envelopes.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_sim_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "device-simulator")
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")

for d in [drone_sim_dir, drone_engine_dir]:
    if d not in sys.path:
        sys.path.append(d)

from flight_anomaly_detector import (
    CompositeFlightAnomalyDetector,
    FlightAnomalySeverity,
    Geofence,
)
from physics_engine import DronePhysicsEngine, FaultType, FlightMode


class TestDroneFlightEngine(unittest.TestCase):

    def setUp(self):
        self.physics = DronePhysicsEngine(start_lat=37.7749, start_lon=-122.4194)
        self.safety_detector = CompositeFlightAnomalyDetector(
            geofence=Geofence(
                center_lat=37.7749,
                center_lon=-122.4194,
                max_radius_meters=2000.0,
                max_altitude_m=125.0,
            )
        )

    def test_physics_takeoff_and_stabilization(self):
        # Initial ground state
        self.assertEqual(self.physics.alt, 0.0)
        self.assertEqual(self.physics.flight_mode, FlightMode.TAKEOFF)

        # Climb to target altitude
        for _ in range(35):
            state = self.physics.step(dt=1.0)

        self.assertGreaterEqual(state.altitude_m, 110.0)
        self.assertEqual(len(state.motor_rpms), 4)
        self.assertTrue(all(rpm > 3000 for rpm in state.motor_rpms))
        self.assertGreater(state.ground_speed_kmh, 0.0)

    def test_physics_fault_injection_rotor_stall(self):
        self.physics.inject_fault(FaultType.ROTOR_STALL)
        state = self.physics.step(dt=1.0)
        self.assertEqual(state.active_fault, FaultType.ROTOR_STALL)
        self.assertEqual(state.motor_rpms[2], 0.0)
        self.assertLess(state.vertical_speed_mps, -5.0)

    def test_physics_fault_injection_battery_runaway(self):
        self.physics.inject_fault(FaultType.BATTERY_RUNAWAY)
        state = self.physics.step(dt=1.0)
        self.assertGreater(state.battery_temp_c, 30.0)

    def test_safety_detector_normal_envelope(self):
        nominal_telemetry = {
            "drone_id": "DRONE-001",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.7750,
            "longitude": -122.4195,
            "altitude_m": 100.0,
            "speed_kmh": 45.0,
            "vertical_speed_mps": 0.2,
            "pitch_deg": 2.0,
            "roll_deg": -1.0,
            "battery_pct": 85.0,
            "battery_voltage_v": 15.4,
            "battery_temp_c": 35.0,
        }
        anomalies = self.safety_detector.evaluate(nominal_telemetry)
        self.assertEqual(len(anomalies), 0)

    def test_safety_detector_geofence_breach(self):
        breached_telemetry = {
            "drone_id": "DRONE-001",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.8500,  # ~8km away from center
            "longitude": -122.4195,
            "altitude_m": 100.0,
            "speed_kmh": 45.0,
            "vertical_speed_mps": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
            "battery_pct": 80.0,
        }
        anomalies = self.safety_detector.evaluate(breached_telemetry)
        self.assertGreaterEqual(len(anomalies), 1)
        anomaly_types = [a.anomaly_type for a in anomalies]
        self.assertIn("GEOFENCE_LATERAL_BREACH", anomaly_types)

    def test_safety_detector_freefall_and_attitude_tilt(self):
        freefall_telemetry = {
            "drone_id": "DRONE-001",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "altitude_m": 80.0,
            "speed_kmh": 20.0,
            "vertical_speed_mps": -12.5,  # Freefall
            "pitch_deg": 52.0,  # Severe tilt
            "roll_deg": 10.0,
            "battery_pct": 75.0,
        }
        anomalies = self.safety_detector.evaluate(freefall_telemetry)
        anomaly_types = [a.anomaly_type for a in anomalies]
        self.assertIn("FREEFALL_UNCONTROLLED_DESCENT", anomaly_types)
        self.assertIn("EXCESSIVE_ATTITUDE_TILT", anomaly_types)


if __name__ == "__main__":
    unittest.main()
