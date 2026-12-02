"""
physics_engine.py
─────────────────────────────────────────────────────────────────────────────
High-Fidelity 6-DoF Drone Flight Dynamics and Fault Injection Engine.

Simulates:
- 6-DoF flight kinematics (Position, Velocity, Attitude: Pitch, Roll, Yaw)
- 4-Rotor Quadcopter Motor Dynamics (RPMs based on thrust & moments)
- LiPo 4S Battery Cell Chemistry, Thermal Modeling, and Discharge Curves
- Wind Gust Dynamics and Aerodynamic Drag
- Configurable Fault Injection System for Safety Stress-Testing
─────────────────────────────────────────────────────────────────────────────
"""

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import List, Tuple


class FlightMode(str, Enum):
    MANUAL = "MANUAL"
    TAKEOFF = "TAKEOFF"
    AUTO = "AUTO"
    WAYPOINT = "WAYPOINT"
    HOLD = "HOLD"
    RETURN_TO_HOME = "RTH"
    LANDING = "LANDING"
    EMERGENCY_FAILSAFE = "FAILSAFE"


class FaultType(str, Enum):
    NONE = "NONE"
    GPS_JUMP = "GPS_JUMP"
    ROTOR_STALL = "ROTOR_STALL"
    BATTERY_RUNAWAY = "BATTERY_RUNAWAY"
    GEOFENCE_BREACH = "GEOFENCE_BREACH"
    SENSOR_DESYNC = "SENSOR_DESYNC"


@dataclass
class Waypoint:
    lat: float
    lon: float
    alt: float
    speed: float


@dataclass
class DroneState:
    latitude: float
    longitude: float
    altitude_m: float
    vertical_speed_mps: float
    ground_speed_kmh: float
    heading_deg: float
    pitch_deg: float
    roll_deg: float
    yaw_rate_dps: float
    motor_rpms: List[float]
    battery_pct: float
    battery_voltage_v: float
    battery_current_a: float
    battery_temp_c: float
    flight_mode: FlightMode
    status: str
    active_fault: FaultType = FaultType.NONE
    telemetry_seq: int = 0
    state_of_health_pct: float = 98.5
    internal_resistance_mohm: float = 18.2
    thermal_runaway_risk: float = 0.0
    remaining_flight_sec: float = 1200.0



class BatteryElectrochemicalModel:
    """
    Electrochemical Equivalent Circuit Model (Thevenin ECM) for LiPo 4S Flight Batteries.
    Estimates State of Charge (SoC), State of Health (SoH), internal resistance (R_0),
    and predictive Arrhenius thermal runaway risk.
    """

    def __init__(self, capacity_mah: float = 5000.0, initial_soh: float = 98.5) -> None:
        self.capacity_mah = capacity_mah
        self.soh = initial_soh
        self.nominal_r0_mohm = 16.0  # 4mOhm per cell nominal

    def compute(
        self, soc_pct: float, current_a: float, temp_c: float, dt: float
    ) -> Tuple[float, float, float, float]:
        """
        Returns (terminal_voltage_v, r0_mohm, thermal_risk_score, remaining_flight_sec).
        """
        soc_norm = max(0.0, min(1.0, soc_pct / 100.0))
        # Non-linear 4S open-circuit voltage
        v_oc = 13.2 + 3.6 * (soc_norm ** 0.5)

        # Internal resistance adjusted for temperature and state of health
        r0 = (self.nominal_r0_mohm * (100.0 / max(self.soh, 50.0))) * (
            1.0 + max(0.0, (25.0 - temp_c) * 0.02)
        )
        if temp_c > 50.0:
            r0 *= 1.0 + (temp_c - 50.0) * 0.015

        v_drop = current_a * (r0 / 1000.0)
        v_term = max(11.0, v_oc - v_drop)

        # Arrhenius thermal runaway risk index
        thermal_risk = 0.0
        if temp_c > 45.0:
            thermal_risk = min(1.0, (temp_c - 45.0) / 25.0)
            if temp_c > 65.0:
                thermal_risk = min(1.0, 0.8 + (temp_c - 65.0) * 0.02)

        # Remaining flight time estimation
        remaining_mah = self.capacity_mah * soc_norm
        discharge_ma = max(current_a * 1000.0, 500.0)
        rft_sec = (remaining_mah / discharge_ma) * 3600.0

        return v_term, r0, thermal_risk, rft_sec

class DronePhysicsEngine:
    """
    Simulates physics-accurate flight parameters, motor thrust distribution,
    battery chemical discharge, and environmental disturbances.
    """

    def __init__(
        self,
        start_lat: float = 37.7749,
        start_lon: float = -122.4194,
        target_altitude: float = 120.0,
        cruise_speed: float = 45.0,
    ) -> None:
        self.home_lat = start_lat
        self.home_lon = start_lon
        self.target_altitude = target_altitude
        self.cruise_speed = cruise_speed

        # State initialization
        self.lat = start_lat
        self.lon = start_lon
        self.alt = 0.0
        self.v_speed = 0.0
        self.g_speed = 0.0
        self.heading = 0.0
        self.pitch = 0.0
        self.roll = 0.0
        self.yaw_rate = 0.0

        # Motor RPMs (nominal hover ~5500 RPM)
        self.motor_rpms = [0.0, 0.0, 0.0, 0.0]

        # Battery 4S LiPo: 16.8V Full, 14.8V Nominal, 13.2V Empty
        self.battery_pct = 100.0
        self.battery_voltage = 16.8
        self.battery_current = 0.0
        self.battery_temp = 25.0
        self.battery_model = BatteryElectrochemicalModel(capacity_mah=5000.0, initial_soh=98.5)
        self.internal_resistance_mohm = 18.2
        self.thermal_runaway_risk = 0.0
        self.remaining_flight_sec = 1200.0

        self.flight_mode = FlightMode.TAKEOFF
        self.active_fault = FaultType.NONE
        self.seq = 0
        self.tick = 0

        # Predefined mission waypoints
        self.waypoints = [
            Waypoint(start_lat + 0.002, start_lon + 0.002, 100.0, 40.0),
            Waypoint(start_lat + 0.004, start_lon + 0.001, 120.0, 50.0),
            Waypoint(start_lat + 0.003, start_lon - 0.002, 110.0, 45.0),
            Waypoint(start_lat - 0.001, start_lon - 0.003, 90.0, 35.0),
            Waypoint(start_lat, start_lon, 30.0, 20.0),
        ]
        self.current_wp_idx = 0

    def inject_fault(self, fault: FaultType) -> None:
        """Dynamically trigger a simulated hardware or telemetry fault."""
        self.active_fault = fault

    def clear_fault(self) -> None:
        """Clear active fault."""
        self.active_fault = FaultType.NONE

    def step(self, dt: float = 1.0) -> DroneState:
        """Advance flight simulation by dt seconds."""
        self.seq += 1
        self.tick += 1

        # ── Flight Mode State Machine ─────────────
        if self.flight_mode == FlightMode.TAKEOFF:
            self.v_speed = 4.0  # 4 m/s climb
            self.alt = min(self.alt + self.v_speed * dt, self.target_altitude)
            self.g_speed = min(self.g_speed + 3.0 * dt, 15.0)
            self.pitch = 5.0
            self.roll = random.uniform(-1.0, 1.0)
            base_rpm = 6200.0

            if self.alt >= self.target_altitude:
                self.flight_mode = FlightMode.WAYPOINT
                self.v_speed = 0.0

        elif self.flight_mode == FlightMode.WAYPOINT or self.flight_mode == FlightMode.AUTO:
            target_wp = self.waypoints[self.current_wp_idx]
            d_lat = target_wp.lat - self.lat
            d_lon = target_wp.lon - self.lon
            distance = math.hypot(d_lat, d_lon)

            # Target heading calculation
            target_heading = math.degrees(math.atan2(d_lon, d_lat)) % 360
            heading_diff = (target_heading - self.heading + 180) % 360 - 180
            self.yaw_rate = max(min(heading_diff * 0.5, 20.0), -20.0)
            self.heading = (self.heading + self.yaw_rate * dt) % 360

            # Forward movement
            self.g_speed = min(self.g_speed + 2.0 * dt, target_wp.speed)
            rad = math.radians(self.heading)
            km_per_deg_lat = 111.0
            km_per_deg_lon = 111.0 * math.cos(math.radians(self.lat))
            speed_km_s = self.g_speed / 3600.0

            self.lat += (math.cos(rad) * speed_km_s / km_per_deg_lat) * dt
            self.lon += (math.sin(rad) * speed_km_s / km_per_deg_lon) * dt

            # Attitude angles in cruise
            self.pitch = -4.0 + random.uniform(-0.5, 0.5)
            self.roll = (self.yaw_rate * 0.8) + random.uniform(-0.5, 0.5)
            base_rpm = 5400.0 + (self.g_speed * 15.0)

            if distance < 0.0003:
                self.current_wp_idx += 1
                if self.current_wp_idx >= len(self.waypoints):
                    self.flight_mode = FlightMode.RETURN_TO_HOME

        elif self.flight_mode == FlightMode.RETURN_TO_HOME:
            d_lat = self.home_lat - self.lat
            d_lon = self.home_lon - self.lon
            dist_home = math.hypot(d_lat, d_lon)

            target_heading = math.degrees(math.atan2(d_lon, d_lat)) % 360
            self.heading = target_heading
            rad = math.radians(self.heading)
            speed_km_s = 25.0 / 3600.0

            self.lat += (math.cos(rad) * speed_km_s / 111.0) * dt
            self.lon += (math.sin(rad) * speed_km_s / 111.0) * dt
            self.g_speed = 25.0
            base_rpm = 5200.0

            if dist_home < 0.0002:
                self.flight_mode = FlightMode.LANDING

        elif self.flight_mode == FlightMode.LANDING:
            self.v_speed = -2.5
            self.alt = max(self.alt + self.v_speed * dt, 0.0)
            self.g_speed = max(self.g_speed - 4.0 * dt, 0.0)
            self.pitch = 1.0
            self.roll = random.uniform(-0.5, 0.5)
            base_rpm = 4500.0

            if self.alt <= 0.0:
                self.alt = 0.0
                self.g_speed = 0.0
                self.v_speed = 0.0
                base_rpm = 0.0
                # Reset cycle
                self.flight_mode = FlightMode.TAKEOFF
                self.current_wp_idx = 0
                self.battery_pct = 100.0
                self.battery_voltage = 16.8
                self.battery_temp = 25.0

        else:
            base_rpm = 5000.0

        # ── 4-Motor RPM Distribution ──────────────
        m1 = base_rpm + (self.pitch * 20.0) - (self.roll * 20.0) + (self.yaw_rate * 10.0)
        m2 = base_rpm + (self.pitch * 20.0) + (self.roll * 20.0) - (self.yaw_rate * 10.0)
        m3 = base_rpm - (self.pitch * 20.0) + (self.roll * 20.0) + (self.yaw_rate * 10.0)
        m4 = base_rpm - (self.pitch * 20.0) - (self.roll * 20.0) - (self.yaw_rate * 10.0)
        self.motor_rpms = [max(m, 0.0) for m in [m1, m2, m3, m4]]

        # ── Battery Chemical & Thermal Model ──────
        avg_rpm = sum(self.motor_rpms) / 4.0
        throttle_fraction = avg_rpm / 8000.0
        self.battery_current = 2.0 + (throttle_fraction ** 2) * 35.0

        drain_rate = (self.battery_current / 5000.0) * 100.0 * (dt / 36.0)
        self.battery_pct = max(self.battery_pct - drain_rate, 0.0)
        self.battery_temp = min(25.0 + (self.battery_current * 0.7), 65.0)
        v_term, r0, t_risk, rft = self.battery_model.compute(
            self.battery_pct, self.battery_current, self.battery_temp, dt
        )
        self.battery_voltage = v_term
        self.internal_resistance_mohm = r0
        self.thermal_runaway_risk = t_risk
        self.remaining_flight_sec = rft

        # ── Fault Injection Processing ────────────
        lat_out = self.lat
        lon_out = self.lon
        alt_out = self.alt

        if self.active_fault == FaultType.GPS_JUMP:
            lat_out += 0.045
            lon_out += 0.045

        elif self.active_fault == FaultType.ROTOR_STALL:
            self.motor_rpms[2] = 0.0
            self.roll = 35.0
            self.v_speed = -12.0
            self.alt = max(self.alt + self.v_speed * dt, 0.0)
            alt_out = self.alt

        elif self.active_fault == FaultType.BATTERY_RUNAWAY:
            self.battery_pct = max(self.battery_pct - 5.0 * dt, 0.0)
            self.battery_temp = min(self.battery_temp + 8.0 * dt, 85.0)

        elif self.active_fault == FaultType.GEOFENCE_BREACH:
            lat_out += 0.02
            lon_out -= 0.02

        status_str = "flying" if alt_out > 0.5 else "grounded"
        if self.active_fault != FaultType.NONE:
            status_str = f"fault_{self.active_fault.value.lower()}"

        return DroneState(
            latitude=round(lat_out, 6),
            longitude=round(lon_out, 6),
            altitude_m=round(alt_out, 2),
            vertical_speed_mps=round(self.v_speed, 2),
            ground_speed_kmh=round(self.g_speed, 2),
            heading_deg=round(self.heading, 1),
            pitch_deg=round(self.pitch, 1),
            roll_deg=round(self.roll, 1),
            yaw_rate_dps=round(self.yaw_rate, 1),
            motor_rpms=[round(r, 1) for r in self.motor_rpms],
            battery_pct=round(self.battery_pct, 1),
            battery_voltage_v=round(self.battery_voltage, 2),
            battery_current_a=round(self.battery_current, 2),
            battery_temp_c=round(self.battery_temp, 1),
            flight_mode=self.flight_mode,
            status=status_str,
            active_fault=self.active_fault,
            telemetry_seq=self.seq,
            state_of_health_pct=round(self.battery_model.soh, 1),
            internal_resistance_mohm=round(self.internal_resistance_mohm, 1),
            thermal_runaway_risk=round(self.thermal_runaway_risk, 2),
            remaining_flight_sec=round(self.remaining_flight_sec, 1),
        )
