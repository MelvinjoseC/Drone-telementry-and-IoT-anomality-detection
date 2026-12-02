"""
test_swarm_engine.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Multi-Agent Drone Swarm Coordination & Proximity Engine.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")
for p in [root_dir, drone_engine_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from swarm_engine import CollisionSeverity, SwarmCoordinationEngine


class TestSwarmEngine(unittest.TestCase):

    def setUp(self):
        self.swarm = SwarmCoordinationEngine(warning_distance_m=30.0, critical_distance_m=12.0)

    def test_safe_separation_no_alerts(self):
        # Two drones separated by 200 meters
        self.swarm.update_drone("DRONE-01", lat=37.7749, lon=-122.4194, alt=50.0, vx=0.0, vy=0.0)
        self.swarm.update_drone("DRONE-02", lat=37.7770, lon=-122.4194, alt=50.0, vx=0.0, vy=0.0)

        alerts = self.swarm.evaluate_swarm_airspace()
        self.assertEqual(len(alerts), 0)

    def test_critical_proximity_and_advisory(self):
        # Two drones within 8 meters of each other (critical threshold is 12m)
        self.swarm.update_drone(
            "DRONE-01", lat=37.774900, lon=-122.419400, alt=50.0, vx=0.0, vy=0.0
        )
        self.swarm.update_drone(
            "DRONE-02", lat=37.774900, lon=-122.419480, alt=52.0, vx=0.0, vy=0.0
        )

        alerts = self.swarm.evaluate_swarm_airspace()
        self.assertGreaterEqual(len(alerts), 1)
        alert = alerts[0]
        self.assertEqual(alert.severity, CollisionSeverity.CRITICAL)
        self.assertLess(alert.current_distance_m, 12.0)
        self.assertIn("climb", alert.deconfliction_advisory)

    def test_stale_heartbeat_link_loss(self):
        self.swarm.update_drone("DRONE-01", lat=37.7749, lon=-122.4194, alt=50.0, timestamp=100.0)
        stale = self.swarm.get_stale_drones(now=110.0)  # 10s elapsed > 5s timeout
        self.assertIn("DRONE-01", stale)

    def test_head_on_tcpa_convergence_and_summary(self):
        # Drones 60m apart laterally, converging at 20 m/s relative speed -> TCPA = 3.0s
        self.swarm.update_drone(
            "DRONE-A", lat=37.77490, lon=-122.4194, alt=50.0, vx=10.0, vy=0.0, timestamp=200.0
        )
        self.swarm.update_drone(
            "DRONE-B", lat=37.77544, lon=-122.4194, alt=50.0, vx=-10.0, vy=0.0, timestamp=200.0
        )
        summary = self.swarm.get_swarm_summary(now=201.0)
        self.assertEqual(summary["active_drones"], 2)
        self.assertGreaterEqual(summary["active_spatial_cells"], 1)
        self.assertIsNotNone(summary["min_separation_m"])
        self.assertGreaterEqual(len(summary["alerts"]), 1)
        self.assertEqual(summary["alerts"][0]["severity"], "CRITICAL")

        # Prune stale drones when timestamp advances past timeout
        pruned = self.swarm.prune_stale_drones(now=210.0)
        self.assertEqual(set(pruned), {"DRONE-A", "DRONE-B"})
        self.assertEqual(len(self.swarm.members), 0)


if __name__ == "__main__":
    unittest.main()
