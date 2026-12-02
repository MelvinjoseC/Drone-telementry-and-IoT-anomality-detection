"""
test_protocols.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Binary Serialization and Protocol Buffer Telemetry Codec.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from telemetry_proto.telemetry_codec import TelemetryBinaryCodec


class TestProtocols(unittest.TestCase):

    def test_drone_binary_encode_decode_roundtrip(self):
        original = {
            "drone_id": "DRONE-ALPHA",
            "timestamp_ms": 1725267600000,
            "latitude": 37.774929,
            "longitude": -122.419416,
            "altitude_m": 85.5,
            "vertical_speed_mps": 1.2,
            "speed_kmh": 42.0,
            "heading_deg": 185.0,
            "pitch_deg": 4.5,
            "roll_deg": -2.1,
            "yaw_rate_dps": 0.5,
            "motor_rpms": [5400.0, 5420.0, 5380.0, 5410.0],
            "battery_pct": 82.5,
            "battery_voltage_v": 15.6,
            "battery_current_a": 14.2,
            "battery_temp_c": 34.0,
            "state_of_health_pct": 98.2,
            "internal_resistance_mohm": 17.5,
            "thermal_runaway_risk": 0.05,
            "remaining_flight_sec": 950.0,
            "sequence_number": 42,
        }

        encoded = TelemetryBinaryCodec.encode_drone(original)
        self.assertIsInstance(encoded, bytes)
        # Verify compact binary efficiency (< 130 bytes vs ~500 bytes JSON)
        self.assertLess(len(encoded), 130)

        decoded = TelemetryBinaryCodec.decode_drone(encoded)
        self.assertEqual(decoded["drone_id"], original["drone_id"])
        self.assertAlmostEqual(decoded["latitude"], original["latitude"], places=4)
        self.assertAlmostEqual(decoded["longitude"], original["longitude"], places=4)
        self.assertAlmostEqual(decoded["altitude_m"], original["altitude_m"], places=1)
        self.assertEqual(decoded["sequence_number"], 42)

    def test_sensor_binary_encode_decode_roundtrip(self):
        original = {
            "device_id": "HVAC-SENSOR-99",
            "timestamp_ms": 1725267600000,
            "temperature": 26.85,
            "humidity": 48.5,
            "pressure": 1012.8,
            "vibration_g": 0.042,
            "sequence_number": 100,
        }

        encoded = TelemetryBinaryCodec.encode_sensor(original)
        self.assertIsInstance(encoded, bytes)
        self.assertLess(len(encoded), 60)

        decoded = TelemetryBinaryCodec.decode_sensor(encoded)
        self.assertEqual(decoded["device_id"], original["device_id"])
        self.assertAlmostEqual(decoded["temperature"], original["temperature"], places=1)
        self.assertAlmostEqual(decoded["humidity"], original["humidity"], places=1)

    def test_corrupted_and_truncated_buffers_raise(self):
        with self.assertRaises(ValueError):
            TelemetryBinaryCodec.decode_drone(b"\x44\x52")
        with self.assertRaises(ValueError):
            TelemetryBinaryCodec.decode_sensor(b"\x53\x45\x01\x10short")

        valid = TelemetryBinaryCodec.encode_drone({"drone_id": "DRONE-1"})
        # Corrupt version byte (index 2) to unsupported version 9
        bad_ver = valid[:2] + b"\x09" + valid[3:]
        with self.assertRaises(ValueError):
            TelemetryBinaryCodec.decode_drone(bad_ver)

        # Truncate payload
        with self.assertRaises(ValueError):
            TelemetryBinaryCodec.decode_drone(valid[:-5])

    def test_batch_encode_decode_and_auto_dispatch(self):
        drone_frame = {
            "drone_id": "DRONE-BATCH-1",
            "latitude": 37.77,
            "longitude": -122.41,
            "altitude_m": 55.0,
        }
        sensor_frame = {
            "device_id": "SENSOR-BATCH-1",
            "temperature": 23.4,
            "humidity": 48.0,
            "pressure": 1012.0,
        }

        batch_bytes = TelemetryBinaryCodec.encode_batch(
            drone_frames=[drone_frame],
            sensor_frames=[sensor_frame],
            batch_sent_time_ms=1725267600000,
        )
        decoded_batch = TelemetryBinaryCodec.decode_batch(batch_bytes)
        self.assertEqual(decoded_batch["batch_sent_time_ms"], 1725267600000)
        self.assertEqual(len(decoded_batch["drone_frames"]), 1)
        self.assertEqual(len(decoded_batch["sensor_frames"]), 1)
        self.assertEqual(decoded_batch["drone_frames"][0]["drone_id"], "DRONE-BATCH-1")
        self.assertEqual(decoded_batch["sensor_frames"][0]["device_id"], "SENSOR-BATCH-1")

        kind, single = TelemetryBinaryCodec.decode_frame(
            TelemetryBinaryCodec.encode_sensor(sensor_frame)
        )
        self.assertEqual(kind, "sensor")
        self.assertEqual(single["device_id"], "SENSOR-BATCH-1")


if __name__ == "__main__":
    unittest.main()
