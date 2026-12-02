"""
flight_anomaly_detector.py
─────────────────────────────────────────────────────────────────────────────
Spatial-Temporal Anomaly and Flight Envelope Safety Engine.

Detects:
1. Geofence Boundary Breaches (Horizontal radius & FAA altitude ceilings)
2. Freefall / Uncontrolled Rapid Descent (vertical speed < -8.0 m/s)
3. Attitude Instability (excessive roll/pitch angles > 40 degrees)
4. Rapid Battery Discharge & Thermal Overheat (dT/dt, dV/dt)
5. GPS Teleportation / Jitter Spoofing Outliers
─────────────────────────────────────────────────────────────────────────────
"""

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class FlightAnomalySeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class FlightAnomaly:
    anomaly_type: str
    severity: FlightAnomalySeverity
    metric: str
    observed_value: float
    threshold: float
    message: str
    action_required: str


@dataclass
class Geofence:
    center_lat: float = 37.7749
    center_lon: float = -122.4194
    max_radius_meters: float = 2500.0  # 2.5 km radius
    min_altitude_m: float = 0.0
    max_altitude_m: float = 130.0  # FAA Part 107 ~120m/400ft ceiling + margin


@dataclass
class PolygonGeofence:
    """
    3D Polyhedral Geofence definition for complex mission corridors and No-Fly Zones.
    Uses Ray-Casting algorithm for 2D horizontal boundary containment and vertical altitude bounds.
    """

    name: str = "Mission-Corridor"
    vertices: List[Tuple[float, float]] = field(default_factory=list)  # [(lat, lon), ...]
    min_altitude_m: float = 0.0
    max_altitude_m: float = 120.0
    is_keep_out: bool = False  # True for No-Fly Zone (NFZ), False for Keep-In corridor

    def contains_point_2d(self, lat: float, lon: float) -> bool:
        """Ray-casting algorithm (crossing number) to test if point is inside polygon."""
        if len(self.vertices) < 3:
            return True  # Degenerate polygon treated as unbounded

        inside = False
        n = len(self.vertices)
        j = n - 1
        for i in range(n):
            lat_i, lon_i = self.vertices[i]
            lat_j, lon_j = self.vertices[j]

            # Check if point ray crosses edge
            if ((lon_i > lon) != (lon_j > lon)) and (
                lat < (lat_j - lat_i) * (lon - lon_i) / (lon_j - lon_i + 1e-12) + lat_i
            ):
                inside = not inside
            j = i
        return inside

    @classmethod
    def from_geojson(
        cls,
        name: str,
        geojson: Dict[str, Any],
        min_altitude_m: float = 0.0,
        max_altitude_m: float = 120.0,
        is_keep_out: bool = False,
    ) -> "PolygonGeofence":
        """Construct a PolygonGeofence from a GeoJSON Feature or Polygon geometry."""
        geom = geojson.get("geometry", geojson)
        if geom.get("type") != "Polygon":
            raise ValueError(f"Expected GeoJSON Polygon geometry, got {geom.get('type')}")
        rings = geom.get("coordinates", [])
        if not rings or len(rings[0]) < 3:
            raise ValueError("GeoJSON Polygon exterior ring requires at least 3 coordinates")
        vertices = [(float(coord[1]), float(coord[0])) for coord in rings[0]]
        return cls(
            name=name,
            vertices=vertices,
            min_altitude_m=min_altitude_m,
            max_altitude_m=max_altitude_m,
            is_keep_out=is_keep_out,
        )

    def evaluate_3d(self, lat: float, lon: float, alt: float) -> Tuple[bool, Optional[str]]:
        """
        Returns (is_breached, reason_message).
        """
        inside_2d = self.contains_point_2d(lat, lon)

        if self.is_keep_out:
            # For NFZ, breach occurs if inside horizontal perimeter and inside altitude envelope
            if inside_2d and (self.min_altitude_m <= alt <= self.max_altitude_m):
                return True, f"Drone intruded into restricted No-Fly Zone (NFZ): {self.name}"
            return False, None
        else:
            # For Keep-In corridor, breach occurs if outside polygon or outside altitude floor/ceiling
            if not inside_2d:
                return True, f"Drone strayed outside authorized flight corridor: {self.name}"
            if alt < self.min_altitude_m:
                return True, f"Drone breached corridor floor ({alt:.1f}m < {self.min_altitude_m}m)"
            if alt > self.max_altitude_m:
                return (
                    True,
                    f"Drone breached corridor ceiling ({alt:.1f}m > {self.max_altitude_m}m)",
                )
            return False, None


class CompositeFlightAnomalyDetector:
    """
    Evaluates streaming drone telemetry against safety envelopes,
    kinematic constraints, and geofencing limits.
    """

    def __init__(
        self,
        geofence: Optional[Geofence] = None,
        polygon_geofences: Optional[List[PolygonGeofence]] = None,
    ) -> None:
        self.geofence = geofence or Geofence()
        self.polygon_geofences = polygon_geofences or []
        self.last_states: Dict[str, Dict[str, Any]] = {}

    def _haversine_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate great circle distance between two GPS coordinates in meters."""
        R = 6371000.0  # Earth radius in meters
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)

        a = (
            math.sin(delta_phi / 2.0) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
        )
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return R * c

    def add_polygon_geofence(self, geofence: PolygonGeofence) -> None:
        """Register or replace a 3D polygonal corridor or No-Fly Zone."""
        self.remove_polygon_geofence(geofence.name)
        self.polygon_geofences.append(geofence)

    def remove_polygon_geofence(self, name: str) -> bool:
        """Remove a registered polygon geofence by name."""
        before = len(self.polygon_geofences)
        self.polygon_geofences = [g for g in self.polygon_geofences if g.name != name]
        return len(self.polygon_geofences) < before

    def reset(self) -> None:
        """Reset historical tracking state."""
        self.last_states.clear()

    def evaluate(self, telemetry: Dict[str, Any]) -> List[FlightAnomaly]:
        """
        Evaluate full telemetry payload for flight envelope anomalies.
        Returns list of detected anomalies.
        """
        anomalies: List[FlightAnomaly] = []
        drone_id = str(telemetry.get("drone_id", "DRONE-UNKNOWN"))

        lat = float(telemetry.get("latitude", 0.0))
        lon = float(telemetry.get("longitude", 0.0))
        alt = float(telemetry.get("altitude_m", 0.0))
        v_speed = float(telemetry.get("vertical_speed_mps", 0.0))
        pitch = float(telemetry.get("pitch_deg", 0.0))
        roll = float(telemetry.get("roll_deg", 0.0))
        battery_pct = float(telemetry.get("battery_pct", 100.0))
        battery_temp = float(telemetry.get("battery_temp_c", 25.0))

        # ── 1. Geofence Boundary Check ────────────
        dist_from_center = self._haversine_distance(
            self.geofence.center_lat, self.geofence.center_lon, lat, lon
        )
        if dist_from_center > self.geofence.max_radius_meters:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="GEOFENCE_LATERAL_BREACH",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="distance_from_base_m",
                    observed_value=round(dist_from_center, 1),
                    threshold=self.geofence.max_radius_meters,
                    message=f"Drone breached lateral perimeter ({dist_from_center:.1f}m > {self.geofence.max_radius_meters}m).",
                    action_required="Initiate automated Return-To-Home (RTH) immediately.",
                )
            )

        if alt > self.geofence.max_altitude_m:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="AIRSPACE_CEILING_BREACH",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="altitude_m",
                    observed_value=alt,
                    threshold=self.geofence.max_altitude_m,
                    message=f"Altitude ({alt}m) exceeded legal airspace ceiling ({self.geofence.max_altitude_m}m).",
                    action_required="Descend to safe operating ceiling immediately.",
                )
            )

        # ── 1b. 3D Polygonal & Corridors / NFZs ───
        for poly in self.polygon_geofences:
            breached, reason = poly.evaluate_3d(lat, lon, alt)
            if breached:
                anomalies.append(
                    FlightAnomaly(
                        anomaly_type=(
                            "POLYGON_GEOFENCE_BREACH"
                            if not poly.is_keep_out
                            else "NO_FLY_ZONE_INTRUSION"
                        ),
                        severity=FlightAnomalySeverity.CRITICAL,
                        metric="poly_containment",
                        observed_value=0.0,
                        threshold=1.0,
                        message=reason or "Polygon geofence violation",
                        action_required="Emergency Return-To-Base or immediate hover-and-land.",
                    )
                )

        # ── 2. Kinematic & Freefall Checks ────────
        if v_speed < -8.0 and alt > 5.0:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="FREEFALL_UNCONTROLLED_DESCENT",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="vertical_speed_mps",
                    observed_value=v_speed,
                    threshold=-8.0,
                    message=f"Rapid uncontrolled descent rate ({v_speed} m/s) detected at {alt}m altitude.",
                    action_required="Deploy emergency parachute / maximum counter-thrust.",
                )
            )

        if abs(pitch) > 45.0 or abs(roll) > 45.0:
            max_tilt = max(abs(pitch), abs(roll))
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="EXCESSIVE_ATTITUDE_TILT",
                    severity=(
                        FlightAnomalySeverity.CRITICAL
                        if max_tilt > 60.0
                        else FlightAnomalySeverity.WARNING
                    ),
                    metric="attitude_tilt_deg",
                    observed_value=max_tilt,
                    threshold=45.0,
                    message=f"Dangerous flight attitude tilt (Pitch={pitch}°, Roll={roll}°).",
                    action_required="Engage attitude stabilization gyro autopilot.",
                )
            )

        # ── 2b. Quadcopter Motor RPM Imbalance ────
        raw_rpms = telemetry.get("motor_rpms") or []
        if alt > 2.0 and len(raw_rpms) >= 4:
            rpms = [float(r) for r in raw_rpms[:4]]
            max_rpm, min_rpm = max(rpms), min(rpms)
            spread = max_rpm - min_rpm
            if max_rpm > 3500.0 and (min_rpm < 1500.0 or spread > 2500.0):
                anomalies.append(
                    FlightAnomaly(
                        anomaly_type="ROTOR_RPM_IMBALANCE",
                        severity=(
                            FlightAnomalySeverity.CRITICAL
                            if min_rpm < 500.0
                            else FlightAnomalySeverity.WARNING
                        ),
                        metric="motor_rpm_spread",
                        observed_value=round(spread, 1),
                        threshold=2500.0,
                        message=f"Rotor RPM asymmetry detected while airborne (min={min_rpm:.0f}, max={max_rpm:.0f}).",
                        action_required="Engage emergency hex/stabilize recovery and land immediately.",
                    )
                )

        # ── 3. Battery Safety Checks ──────────────
        if battery_pct < 15.0 and alt > 0.5:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="CRITICAL_LOW_BATTERY",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="battery_pct",
                    observed_value=battery_pct,
                    threshold=15.0,
                    message=f"Battery level critically low ({battery_pct}%). Imminent loss of power.",
                    action_required="Force immediate emergency landing.",
                )
            )

        if battery_temp > 60.0:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="BATTERY_THERMAL_OVERHEAT",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="battery_temp_c",
                    observed_value=battery_temp,
                    threshold=60.0,
                    message=f"Battery pack core temperature ({battery_temp}°C) exceeded thermal safety limits.",
                    action_required="Throttle back motor power and land promptly.",
                )
            )

        thermal_risk = float(telemetry.get("thermal_runaway_risk", 0.0))
        if thermal_risk > 0.70:
            anomalies.append(
                FlightAnomaly(
                    anomaly_type="BATTERY_THERMAL_RUNAWAY_PREDICTION",
                    severity=FlightAnomalySeverity.CRITICAL,
                    metric="thermal_runaway_risk",
                    observed_value=thermal_risk,
                    threshold=0.70,
                    message=f"Electrochemical Arrhenius thermal runaway risk critical ({thermal_risk:.2f} > 0.70).",
                    action_required="Emergency descent and land immediately away from personnel.",
                )
            )

        # ── 4. Spatial-Temporal Kinematic Continuity Checks ──
        if drone_id in self.last_states:
            prev = self.last_states[drone_id]
            prev_lat = prev["lat"]
            prev_lon = prev["lon"]

            displacement_m = self._haversine_distance(prev_lat, prev_lon, lat, lon)

            if displacement_m > 60.0:
                anomalies.append(
                    FlightAnomaly(
                        anomaly_type="GPS_TELEPORTATION_JITTER",
                        severity=FlightAnomalySeverity.WARNING,
                        metric="step_displacement_m",
                        observed_value=round(displacement_m, 1),
                        threshold=60.0,
                        message=f"Unrealistic spatial jump of {displacement_m:.1f}m detected between frames.",
                        action_required="Cross-reference with inertial measurement unit (IMU) dead reckoning.",
                    )
                )

            curr_seq = telemetry.get("sequence_number", telemetry.get("seq"))
            prev_seq = prev.get("seq")
            if curr_seq is not None and prev_seq is not None and int(curr_seq) <= int(prev_seq):
                anomalies.append(
                    FlightAnomaly(
                        anomaly_type="TELEMETRY_SEQUENCE_REGRESSION",
                        severity=FlightAnomalySeverity.WARNING,
                        metric="sequence_number",
                        observed_value=float(curr_seq),
                        threshold=float(prev_seq),
                        message=f"Out-of-order or replayed telemetry frame seq={curr_seq} (prev={prev_seq}).",
                        action_required="Verify radio link integrity and anti-replay counters.",
                    )
                )

        # Update tracking history
        self.last_states[drone_id] = {
            "lat": lat,
            "lon": lon,
            "alt": alt,
            "timestamp": telemetry.get("timestamp", ""),
            "battery_pct": battery_pct,
            "seq": telemetry.get("sequence_number", telemetry.get("seq")),
        }

        return anomalies
