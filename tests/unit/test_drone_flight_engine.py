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
    PolygonGeofence,
)
from kalman_filter import DroneExtendedKalmanFilter, EKFState
from physics_engine import BatteryElectrochemicalModel, DronePhysicsEngine, FaultType, FlightMode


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

    def test_kalman_filter_prediction_and_gps_update(self):
        ekf = DroneExtendedKalmanFilter(origin_lat=37.7749, origin_lon=-122.4194)
        # Predict forward with small forward acceleration
        ekf.predict(ax=1.0, ay=0.0, az=0.0, p=0.0, q=0.0, r=0.0, dt=0.1)
        state_pred = ekf.get_estimated_state()
        self.assertGreater(state_pred.vx, 0.0)

        # Measurement update with GPS
        updated = ekf.update_gps(lat=37.7750, lon=-122.4194, alt=10.0)
        self.assertTrue(updated)
        state_updated = ekf.get_estimated_state()
        self.assertTrue(state_updated.gps_healthy)

    def test_kalman_filter_gps_spoofing_gate(self):
        ekf = DroneExtendedKalmanFilter(origin_lat=37.7749, origin_lon=-122.4194)
        # Attempt massive 100km teleportation jump
        rejected = ekf.update_gps(lat=38.7749, lon=-122.4194, alt=100.0)
        self.assertFalse(rejected)  # Must be rejected by innovation gating

    def test_kalman_filter_barometer_nan_and_reset(self):
        ekf = DroneExtendedKalmanFilter(origin_lat=37.7749, origin_lon=-122.4194)
        for _ in range(5):
            ekf.update_gps(lat=37.7749, lon=-122.4194, alt=45.0)
        self.assertTrue(ekf.update_barometer(46.2))
        self.assertFalse(ekf.update_barometer(150.0))  # Barometer spike rejected
        lat, lon, alt = ekf.get_geodetic_estimate()
        self.assertAlmostEqual(lat, 37.7749, places=4)
        self.assertAlmostEqual(lon, -122.4194, places=4)
        self.assertGreater(alt, 35.0)

        # NaN inputs must be rejected safely without corrupting filter state
        self.assertFalse(ekf.update_barometer(float("nan")))
        self.assertFalse(ekf.update_gps(float("nan"), -122.4194, 45.0))
        ekf.predict(ax=float("nan"), ay=0.0, az=0.0, p=0.0, q=0.0, r=0.0, dt=0.1)
        ekf.reset()
        self.assertEqual(ekf.state, [0.0] * 9)

    def test_polygon_geofence_containment_and_breach(self):
        # Define a square flight corridor around SF
        # [ (37.77, -122.42), (37.78, -122.42), (37.78, -122.41), (37.77, -122.41) ]
        corridor = PolygonGeofence(
            name="Downtown-Corridor",
            vertices=[
                (37.770, -122.420),
                (37.780, -122.420),
                (37.780, -122.410),
                (37.770, -122.410),
            ],
            min_altitude_m=10.0,
            max_altitude_m=100.0,
            is_keep_out=False,
        )

        # Inside corridor
        breach, _ = corridor.evaluate_3d(lat=37.775, lon=-122.415, alt=50.0)
        self.assertFalse(breach)

        # Outside polygon horizontally
        breach_horiz, msg = corridor.evaluate_3d(lat=37.790, lon=-122.415, alt=50.0)
        self.assertTrue(breach_horiz)
        self.assertIn("strayed outside", msg)

        # Inside polygon but breaching altitude ceiling
        breach_ceil, msg_ceil = corridor.evaluate_3d(lat=37.775, lon=-122.415, alt=120.0)
        self.assertTrue(breach_ceil)
        self.assertIn("breached corridor ceiling", msg_ceil)

    def test_polygon_no_fly_zone_intrusion(self):
        nfz = PolygonGeofence(
            name="Airport-NFZ",
            vertices=[
                (37.610, -122.390),
                (37.630, -122.390),
                (37.630, -122.370),
                (37.610, -122.370),
            ],
            min_altitude_m=0.0,
            max_altitude_m=400.0,
            is_keep_out=True,
        )

        # Clear of NFZ
        breach_clear, _ = nfz.evaluate_3d(lat=37.700, lon=-122.400, alt=50.0)
        self.assertFalse(breach_clear)

        # Intrusion into NFZ
        breach_intrus, msg = nfz.evaluate_3d(lat=37.620, lon=-122.380, alt=100.0)
        self.assertTrue(breach_intrus)
        self.assertIn("restricted No-Fly Zone", msg)

    def test_battery_electrochemical_model_and_thermal_runaway(self):
        bat = BatteryElectrochemicalModel(capacity_mah=5000.0, initial_soh=98.5)
        # Normal discharge at 25C, 10A draw
        v_term, r0, risk, rft = bat.compute(soc_pct=80.0, current_a=10.0, temp_c=25.0, dt=1.0)
        self.assertGreater(v_term, 14.0)
        self.assertLess(v_term, 16.8)
        self.assertEqual(risk, 0.0)
        self.assertGreater(rft, 600.0)

        # High temperature overheating (68C) triggering thermal runaway risk
        _, _, high_risk, _ = bat.compute(soc_pct=50.0, current_a=35.0, temp_c=68.0, dt=1.0)
        self.assertGreater(high_risk, 0.70)

    def test_rotor_imbalance_and_sequence_regression_detection(self):
        frame_1 = {
            "drone_id": "DRONE-ROTOR-1",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "altitude_m": 60.0,
            "speed_kmh": 30.0,
            "vertical_speed_mps": -1.0,
            "pitch_deg": 5.0,
            "roll_deg": 4.0,
            "motor_rpms": [5600.0, 5600.0, 0.0, 5600.0],
            "battery_pct": 80.0,
            "sequence_number": 10,
        }
        anomalies_1 = self.safety_detector.evaluate(frame_1)
        types_1 = [a.anomaly_type for a in anomalies_1]
        self.assertIn("ROTOR_RPM_IMBALANCE", types_1)

        # Send stale/replayed sequence number
        frame_2 = {**frame_1, "motor_rpms": [5500.0, 5500.0, 5500.0, 5500.0], "sequence_number": 9}
        anomalies_2 = self.safety_detector.evaluate(frame_2)
        types_2 = [a.anomaly_type for a in anomalies_2]
        self.assertIn("TELEMETRY_SEQUENCE_REGRESSION", types_2)

    def test_geojson_polygon_loader_and_dynamic_registration(self):
        geojson = {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [-122.425, 37.770],
                        [-122.415, 37.770],
                        [-122.415, 37.780],
                        [-122.425, 37.780],
                        [-122.425, 37.770],
                    ]
                ],
            },
        }
        nfz = PolygonGeofence.from_geojson(
            "GeoJSON-NFZ", geojson, max_altitude_m=150.0, is_keep_out=True
        )
        self.safety_detector.add_polygon_geofence(nfz)
        anomalies = self.safety_detector.evaluate(
            {
                "drone_id": "DRONE-NFZ",
                "latitude": 37.775,
                "longitude": -122.420,
                "altitude_m": 50.0,
                "battery_pct": 90.0,
            }
        )
        self.assertIn("NO_FLY_ZONE_INTRUSION", [a.anomaly_type for a in anomalies])
        self.assertTrue(self.safety_detector.remove_polygon_geofence("GeoJSON-NFZ"))
        self.assertFalse(self.safety_detector.remove_polygon_geofence("GeoJSON-NFZ"))


if __name__ == "__main__":
    unittest.main()
