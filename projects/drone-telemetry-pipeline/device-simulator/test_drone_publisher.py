import base64
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Add the device-simulator directory to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Mock paho module before importing drone_publisher
mock_mqtt = MagicMock()
sys.modules["paho"] = MagicMock()
sys.modules["paho.mqtt"] = MagicMock()
sys.modules["paho.mqtt.client"] = mock_mqtt

import drone_publisher
from physics_engine import FaultType, FlightMode


class TestDronePublisher(unittest.TestCase):

    def setUp(self):
        self.simulator = drone_publisher.DroneSimulator()

    def test_drone_simulator_initial_state(self):
        self.assertEqual(self.simulator.flight_mode, "TAKEOFF")
        self.assertEqual(self.simulator.altitude, 0.0)
        self.assertEqual(self.simulator.battery, 100.0)
        self.assertEqual(self.simulator.speed, 0.0)

    def test_drone_simulator_takeoff_and_flight_dynamics(self):
        # Update first tick
        data = self.simulator.update()
        self.assertEqual(data["flight_mode"], "TAKEOFF")
        self.assertGreater(data["altitude_m"], 0.0)
        self.assertIn("pitch_deg", data)
        self.assertIn("roll_deg", data)
        self.assertIn("motor_rpms", data)
        self.assertEqual(len(data["motor_rpms"]), 4)
        self.assertIn("battery_voltage_v", data)
        self.assertIn("battery_temp_c", data)

    def test_drone_simulator_transition_to_mission(self):
        # Advance through takeoff until target altitude is reached
        for _ in range(35):
            data = self.simulator.update()

        self.assertIn(data["flight_mode"], ["WAYPOINT", "AUTO", "HOLD"])
        self.assertLess(data["battery_pct"], 100.0)
        self.assertEqual(data["status"], "flying")

    def test_drone_fault_injection(self):
        # Inject GPS Jump fault
        self.simulator.inject_fault("gps_jump")
        data = self.simulator.update()
        self.assertEqual(data["active_fault"], "GPS_JUMP")
        self.assertEqual(data["status"], "fault_gps_jump")

        # Inject Rotor Stall fault
        self.simulator.inject_fault("rotor_stall")
        data = self.simulator.update()
        self.assertEqual(data["active_fault"], "ROTOR_STALL")
        self.assertEqual(data["motor_rpms"][2], 0.0)

    @patch("drone_publisher.os.path.exists", return_value=True)
    @patch("drone_publisher.mqtt.Client")
    def test_setup_mqtt_tls(self, mock_client_class, mock_exists):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance

        client = drone_publisher.setup_mqtt(use_tls=True)

        mock_client_class.assert_called_once_with(client_id="DRONE-001")
        mock_client_instance.tls_set.assert_called_once()
        self.assertEqual(client, mock_client_instance)

    @patch("drone_publisher.mqtt.Client")
    def test_setup_mqtt_local(self, mock_client_class):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance

        client = drone_publisher.setup_mqtt(use_tls=False)
        mock_client_instance.tls_set.assert_not_called()
        self.assertEqual(client, mock_client_instance)


if __name__ == "__main__":
    unittest.main()
