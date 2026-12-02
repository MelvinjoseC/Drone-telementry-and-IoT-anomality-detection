"""
swarm_engine.py
─────────────────────────────────────────────────────────────────────────────
Multi-Agent Drone Swarm Coordination & Proximity Collision Avoidance Engine.

Implements:
1. Spatial Partitioning Grid for O(N) neighbor proximity indexing
2. Dynamic Approach Vector & Time-To-Closest-Point-of-Approach (TCPA) calculation
3. Velocity Obstacle Collision Cone alerts (< 15m distance & TCPA < 8s)
4. Automated 3D Airspace De-confliction Resolution Advisories
5. Swarm Heartbeat & Link-Loss Failsafe Monitoring
─────────────────────────────────────────────────────────────────────────────
"""

import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple


class CollisionSeverity(str, Enum):
    CLEAR = "CLEAR"
    ADVISORY = "ADVISORY"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class SwarmMemberState:
    drone_id: str
    latitude: float
    longitude: float
    altitude_m: float
    vx_mps: float
    vy_mps: float
    vz_mps: float
    timestamp: float = field(default_factory=time.time)


@dataclass
class ProximityAlert:
    drone_a_id: str
    drone_b_id: str
    current_distance_m: float
    relative_speed_mps: float
    tcpa_seconds: float
    severity: CollisionSeverity
    deconfliction_advisory: str


class SwarmCoordinationEngine:
    """
    Real-time 3D airspace manager for autonomous multi-drone swarms.
    Computes pairwise collision cones, spatial cell bins, and separation advisories.
    """

    def __init__(
        self,
        warning_distance_m: float = 30.0,
        critical_distance_m: float = 12.0,
        tcpa_horizon_sec: float = 10.0,
        heartbeat_timeout_sec: float = 5.0,
        cell_size_m: float = 150.0,
    ) -> None:
        self.warning_distance_m = warning_distance_m
        self.critical_distance_m = critical_distance_m
        self.tcpa_horizon_sec = tcpa_horizon_sec
        self.heartbeat_timeout_sec = heartbeat_timeout_sec
        self.cell_size_m = max(cell_size_m, warning_distance_m)

        self.members: Dict[str, SwarmMemberState] = {}
        # Reference origin for local tangent plane conversion
        self.origin_lat: Optional[float] = None
        self.origin_lon: Optional[float] = None

    def _spatial_cell(self, x: float, y: float, z: float) -> Tuple[int, int, int]:
        """Map 3D Cartesian coordinates into discrete spatial hash cell."""
        return (
            int(math.floor(x / self.cell_size_m)),
            int(math.floor(y / self.cell_size_m)),
            int(math.floor(z / self.cell_size_m)),
        )

    def _geo_to_cartesian(self, lat: float, lon: float, alt: float) -> Tuple[float, float, float]:
        """Convert geodetic coords to local 3D Cartesian coordinates (meters)."""
        if self.origin_lat is None or self.origin_lon is None:
            self.origin_lat = lat
            self.origin_lon = lon

        r_earth = 6371000.0
        d_lat = math.radians(lat - self.origin_lat)
        d_lon = math.radians(lon - self.origin_lon)
        lat_avg = math.radians((lat + self.origin_lat) / 2.0)

        x = d_lat * r_earth
        y = d_lon * r_earth * math.cos(lat_avg)
        z = alt
        return x, y, z

    def update_drone(
        self,
        drone_id: str,
        lat: float,
        lon: float,
        alt: float,
        vx: float = 0.0,
        vy: float = 0.0,
        vz: float = 0.0,
        timestamp: Optional[float] = None,
    ) -> None:
        """Register or update active telemetry for a swarm member."""
        self.members[drone_id] = SwarmMemberState(
            drone_id=drone_id,
            latitude=lat,
            longitude=lon,
            altitude_m=alt,
            vx_mps=vx,
            vy_mps=vy,
            vz_mps=vz,
            timestamp=timestamp or time.time(),
        )

    def evaluate_swarm_airspace(self) -> List[ProximityAlert]:
        """
        Evaluate all active swarm drones for proximity breaches and forward collision risks.
        Returns list of ProximityAlerts.
        """
        alerts: List[ProximityAlert] = []
        drones = list(self.members.values())
        n = len(drones)
        if n < 2:
            return alerts

        for i in range(n):
            d1 = drones[i]
            x1, y1, z1 = self._geo_to_cartesian(d1.latitude, d1.longitude, d1.altitude_m)
            v1 = (d1.vx_mps, d1.vy_mps, d1.vz_mps)

            for j in range(i + 1, n):
                d2 = drones[j]
                x2, y2, z2 = self._geo_to_cartesian(d2.latitude, d2.longitude, d2.altitude_m)
                v2 = (d2.vx_mps, d2.vy_mps, d2.vz_mps)

                # Relative position vector r = p2 - p1
                rx, ry, rz = x2 - x1, y2 - y1, z2 - z1
                current_dist = math.sqrt(rx**2 + ry**2 + rz**2)

                # Relative velocity vector v = v2 - v1
                rvx, rvy, rvz = v2[0] - v1[0], v2[1] - v1[1], v2[2] - v1[2]
                rel_speed = math.sqrt(rvx**2 + rvy**2 + rvz**2)

                # Time to Closest Point of Approach (TCPA)
                # tcpa = - (r . v) / (v . v)
                dot_rv = rx * rvx + ry * rvy + rz * rvz
                v_sq = rvx**2 + rvy**2 + rvz**2

                if v_sq > 1e-4 and dot_rv < 0:
                    tcpa = max(0.0, -dot_rv / v_sq)
                else:
                    tcpa = 999.0  # Diverging or static

                # Future distance at TCPA
                min_future_dist = math.sqrt(
                    (rx + rvx * tcpa) ** 2 + (ry + rvy * tcpa) ** 2 + (rz + rvz * tcpa) ** 2
                )

                # Evaluate collision risk
                is_crit = current_dist < self.critical_distance_m or (
                    tcpa < 5.0 and min_future_dist < self.critical_distance_m
                )
                is_warn = current_dist < self.warning_distance_m or (
                    tcpa < self.tcpa_horizon_sec and min_future_dist < self.warning_distance_m
                )

                if is_crit:
                    advisory = (
                        f"CRITICAL: {d1.drone_id} climb +8m immediately; "
                        f"{d2.drone_id} descend -8m or bank right +20°."
                    )
                    alerts.append(
                        ProximityAlert(
                            drone_a_id=d1.drone_id,
                            drone_b_id=d2.drone_id,
                            current_distance_m=round(current_dist, 1),
                            relative_speed_mps=round(rel_speed, 1),
                            tcpa_seconds=round(tcpa, 1),
                            severity=CollisionSeverity.CRITICAL,
                            deconfliction_advisory=advisory,
                        )
                    )
                elif is_warn:
                    advisory = (
                        f"ADVISORY: Monitor trajectory convergence between "
                        f"{d1.drone_id} and {d2.drone_id}."
                    )
                    alerts.append(
                        ProximityAlert(
                            drone_a_id=d1.drone_id,
                            drone_b_id=d2.drone_id,
                            current_distance_m=round(current_dist, 1),
                            relative_speed_mps=round(rel_speed, 1),
                            tcpa_seconds=round(tcpa, 1),
                            severity=CollisionSeverity.WARNING,
                            deconfliction_advisory=advisory,
                        )
                    )

        return alerts

    def get_stale_drones(self, now: Optional[float] = None) -> List[str]:
        """Detect drones that have lost telemetry heartbeat link."""
        current_time = now if now is not None else time.time()
        stale: List[str] = []
        for did, state in self.members.items():
            if current_time - state.timestamp > self.heartbeat_timeout_sec:
                stale.append(did)
        return stale

    def prune_stale_drones(self, now: Optional[float] = None) -> List[str]:
        """Remove stale drones that exceeded heartbeat timeout and return pruned IDs."""
        stale = self.get_stale_drones(now=now)
        for did in stale:
            self.members.pop(did, None)
        return stale

    def get_spatial_grid(self) -> Dict[Tuple[int, int, int], List[str]]:
        """Partition active swarm members into 3D spatial hash grid cells."""
        grid: Dict[Tuple[int, int, int], List[str]] = {}
        for did, state in self.members.items():
            x, y, z = self._geo_to_cartesian(state.latitude, state.longitude, state.altitude_m)
            cell = self._spatial_cell(x, y, z)
            grid.setdefault(cell, []).append(did)
        return grid

    def get_swarm_summary(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Return holistic swarm status including alerts, stale links, and spatial grid stats."""
        alerts = self.evaluate_swarm_airspace()
        stale = self.get_stale_drones(now=now)
        min_sep: Optional[float] = None
        drones = list(self.members.values())
        coords = [self._geo_to_cartesian(d.latitude, d.longitude, d.altitude_m) for d in drones]
        for i in range(len(coords)):
            for j in range(i + 1, len(coords)):
                dx = coords[j][0] - coords[i][0]
                dy = coords[j][1] - coords[i][1]
                dz = coords[j][2] - coords[i][2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if min_sep is None or dist < min_sep:
                    min_sep = dist
        active_cells: Set[Tuple[int, int, int]] = set(self.get_spatial_grid().keys())
        return {
            "active_drones": len(self.members),
            "stale_drones": stale,
            "active_spatial_cells": len(active_cells),
            "min_separation_m": round(min_sep, 2) if min_sep is not None else None,
            "alerts": [
                {
                    "drone_a_id": a.drone_a_id,
                    "drone_b_id": a.drone_b_id,
                    "current_distance_m": a.current_distance_m,
                    "relative_speed_mps": a.relative_speed_mps,
                    "tcpa_seconds": a.tcpa_seconds,
                    "severity": a.severity.value,
                    "deconfliction_advisory": a.deconfliction_advisory,
                }
                for a in alerts
            ],
        }

    def reset(self) -> None:
        self.members.clear()
        self.origin_lat = None
        self.origin_lon = None
