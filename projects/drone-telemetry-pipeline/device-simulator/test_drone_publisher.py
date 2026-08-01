import unittest
from unittest.mock import MagicMock, patch
import os
import sys

# Add the device-simulator directory to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Mock paho module and submodules before importing drone_publisher
mock_mqtt = MagicMock()
sys.modules['paho'] = MagicMock()
sys.modules['paho.mqtt'] = MagicMock()
sys.modules['paho.mqtt.client'] = mock_mqtt

import drone_publisher

class TestDronePublisher(unittest.TestCase):

    def setUp(self):
        self.simulator = drone_publisher.DroneSimulator()

    def test_drone_simulator_initial_state(self):
        self.assertEqual(self.simulator.flight_mode, "TAKEOFF")
        self.assertEqual(self.simulator.altitude, 0.0)
        self.assertEqual(self.simulator.battery, 100.0)
        self.assertEqual(self.simulator.speed, 0.0)

    def test_drone_simulator_takeoff_phase(self):
        # Update first tick
        data = self.simulator.update()
        self.assertEqual(data["flight_mode"], "TAKEOFF")
        self.assertGreater(data["altitude_m"], 0.0)
        self.assertGreater(data["speed_kmh"], 0.0)
        self.assertEqual(data["battery_pct"], 100.0)  # No battery drain in takeoff first step

    def test_drone_simulator_cruise_phase(self):
        # Tick 1-5 is takeoff, tick 6 is cruise (AUTO)
        for _ in range(6):
            data = self.simulator.update()
        
        self.assertEqual(data["flight_mode"], "AUTO")
        self.assertLess(data["battery_pct"], 100.0)  # Battery should start draining
        self.assertEqual(data["status"], "flying")

    def test_drone_simulator_reset_cycle(self):
        # Ticks up to 61 triggers reset
        for _ in range(62):
            data = self.simulator.update()
            
        # Tick 62 starts takeoff phase and resets battery and altitude
        self.assertEqual(data["flight_mode"], "TAKEOFF")
        self.assertEqual(data["altitude_m"], 20.0)  # first takeoff tick altitude
        self.assertEqual(data["battery_pct"], 100.0)

    @patch('drone_publisher.mqtt.Client')
    def test_setup_mqtt(self, mock_client_class):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance
        
        client = drone_publisher.setup_mqtt()
        
        mock_client_class.assert_called_once_with(client_id="DRONE-001")
        mock_client_instance.tls_set.assert_called_once()
        self.assertEqual(client, mock_client_instance)

if __name__ == '__main__':
    unittest.main()
