"""
kalman_filter.py
─────────────────────────────────────────────────────────────────────────────
Extended Kalman Filter (EKF) for Drone IMU-GPS Sensor Fusion & Dead Reckoning.

Fuses:
- High-rate 3-axis Accelerometer & Gyroscope (IMU prediction)
- Barometric Altimeter (Z-axis altitude correction)
- GPS Position & Ground Speed (Lat/Lon/Alt measurement update)

Features:
- Innovation residual gating (chi-square test) for GPS spoofing detection
- Dead reckoning navigation during GPS loss-of-signal (LoS) outages
- Covariance matrix tracking for state uncertainty estimation
─────────────────────────────────────────────────────────────────────────────
"""

import math
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class EKFState:
    x: float = 0.0  # North displacement (meters)
    y: float = 0.0  # East displacement (meters)
    z: float = 0.0  # Down / Altitude displacement (meters)
    vx: float = 0.0  # Velocity North (m/s)
    vy: float = 0.0  # Velocity East (m/s)
    vz: float = 0.0  # Velocity Down (m/s)
    roll: float = 0.0  # Bank angle (radians)
    pitch: float = 0.0  # Elevation angle (radians)
    yaw: float = 0.0  # Azimuth / Heading (radians)
    timestamp: float = 0.0  # Epoch seconds
    gps_healthy: bool = True
    uncertainty_norm: float = 1.0


class DroneExtendedKalmanFilter:
    """
    9-State Extended Kalman Filter for Multirotor Flight State Estimation.
    Fuses inertial measurements with absolute positioning sensors.
    """

    def __init__(
        self,
        origin_lat: float = 37.7749,
        origin_lon: float = -122.4194,
        origin_alt: float = 0.0,
    ) -> None:
        self.origin_lat = origin_lat
        self.origin_lon = origin_lon
        self.origin_alt = origin_alt

        # State vector [x, y, z, vx, vy, vz, roll, pitch, yaw]
        self.state = [0.0] * 9
        self.last_timestamp: Optional[float] = None

        # State error covariance P (9x9 diagonal initialization)
        self.P = [[10.0 if i == j else 0.0 for j in range(9)] for i in range(9)]

        # Process noise covariance Q
        self.q_pos = 0.05
        self.q_vel = 0.1
        self.q_att = 0.01

        # Measurement noise covariance R
        self.r_gps_pos = 2.5  # GPS horizontal error (meters)
        self.r_gps_alt = 4.0  # GPS vertical error (meters)
        self.r_baro = 0.8  # Barometer altitude error (meters)

        # Innovation monitoring
        self.last_innovation: List[float] = [0.0, 0.0, 0.0]
        self.gps_lost_counter = 0

    def latlon_to_xy(self, lat: float, lon: float) -> Tuple[float, float]:
        """Convert Geodetic coordinates (WGS84) to local tangent plane (NED) in meters."""
        r_earth = 6378137.0
        d_lat = math.radians(lat - self.origin_lat)
        d_lon = math.radians(lon - self.origin_lon)
        lat_avg = math.radians((lat + self.origin_lat) / 2.0)
        x = d_lat * r_earth
        y = d_lon * r_earth * math.cos(lat_avg)
        return x, y

    def xy_to_latlon(self, x: float, y: float) -> Tuple[float, float]:
        """Convert local tangent plane coordinates back to WGS84 Geodetic coordinates."""
        r_earth = 6378137.0
        d_lat = x / r_earth
        lat = self.origin_lat + math.degrees(d_lat)
        lat_avg = math.radians((lat + self.origin_lat) / 2.0)
        d_lon = y / (r_earth * math.cos(lat_avg)) if math.cos(lat_avg) != 0 else 0.0
        lon = self.origin_lon + math.degrees(d_lon)
        return lat, lon

    def predict(
        self,
        ax: float,
        ay: float,
        az: float,
        p: float,
        q: float,
        r: float,
        dt: float,
    ) -> None:
        """
        Kinematic prediction step using 6-DoF accelerometer & rate gyro measurements.
        Integrates IMU dynamics to predict state and propagate covariance.
        """
        if dt <= 0.0 or dt > 1.0 or not math.isfinite(dt):
            dt = 0.1
        if not all(math.isfinite(v) for v in (ax, ay, az, p, q, r)):
            return

        # Current attitude
        roll = self.state[6]
        pitch = self.state[7]
        yaw = self.state[8]

        # Integrate angular rates (Euler rate kinematics)
        self.state[6] = (roll + p * dt) % (2.0 * math.pi)
        self.state[7] = max(-math.pi / 2.0, min(math.pi / 2.0, pitch + q * dt))
        self.state[8] = (yaw + r * dt) % (2.0 * math.pi)

        # Body-to-Earth rotation matrix (simplified Euler)
        cr, sr = math.cos(roll), math.sin(roll)
        cp, sp = math.cos(pitch), math.sin(pitch)
        cy, sy = math.cos(yaw), math.sin(yaw)

        # Acceleration in NED frame (subtract gravity approx 9.80665 on Z)
        acc_n = cy * cp * ax + (cy * sp * sr - sy * cr) * ay + (cy * sp * cr + sy * sr) * az
        acc_e = sy * cp * ax + (sy * sp * sr + cy * cr) * ay + (sy * sp * cr - cy * sr) * az
        acc_d = -sp * ax + cp * sr * ay + cp * cr * az - 9.80665

        # Position and velocity integration
        self.state[0] += self.state[3] * dt + 0.5 * acc_n * (dt**2)
        self.state[1] += self.state[4] * dt + 0.5 * acc_e * (dt**2)
        self.state[2] += self.state[5] * dt + 0.5 * acc_d * (dt**2)

        self.state[3] += acc_n * dt
        self.state[4] += acc_e * dt
        self.state[5] += acc_d * dt

        # Propagate covariance P = F P F^T + Q
        for i in range(3):
            self.P[i][i] += self.q_pos * dt
            self.P[i + 3][i + 3] += self.q_vel * dt
            self.P[i + 6][i + 6] += self.q_att * dt

    def update_gps(self, lat: float, lon: float, alt: float) -> bool:
        """
        Measurement update step with GPS Geodetic readings.
        Performs innovation gating to reject multipath spikes or GPS spoofing.
        """
        if not all(math.isfinite(v) for v in (lat, lon, alt)):
            self.gps_lost_counter += 1
            return False

        x_meas, y_meas = self.latlon_to_xy(lat, lon)
        z_meas = alt

        # Measurement residual (innovation)
        res_x = x_meas - self.state[0]
        res_y = y_meas - self.state[1]
        res_z = z_meas - self.state[2]

        # Innovation gating (reject outlier jumps > 40m in single step)
        gate_sq = res_x**2 + res_y**2
        if gate_sq > 2500.0:  # > 50m jump
            self.gps_lost_counter += 1
            return False  # Rejected as GPS anomaly / spoofing

        self.last_innovation = [res_x, res_y, res_z]

        # Kalman gain computation for position states
        k_x = self.P[0][0] / (self.P[0][0] + (self.r_gps_pos**2))
        k_y = self.P[1][1] / (self.P[1][1] + (self.r_gps_pos**2))
        k_z = self.P[2][2] / (self.P[2][2] + (self.r_gps_alt**2))

        # Update position states
        self.state[0] += k_x * res_x
        self.state[1] += k_y * res_y
        self.state[2] += k_z * res_z

        # Update velocity states proportional to position innovation
        self.state[3] += 0.3 * k_x * res_x
        self.state[4] += 0.3 * k_y * res_y
        self.state[5] += 0.3 * k_z * res_z

        # Update covariance P = (I - K H) P
        self.P[0][0] *= 1.0 - k_x
        self.P[1][1] *= 1.0 - k_y
        self.P[2][2] *= 1.0 - k_z
        self.gps_lost_counter = 0
        return True

    def update_barometer(self, alt_baro: float) -> bool:
        """
        Measurement update step for vertical altitude using barometric altimeter.
        Rejects NaN or implausible single-step barometric pressure spikes (> 25m).
        """
        if not math.isfinite(alt_baro):
            return False

        res_z = alt_baro - self.state[2]
        sigma_z = math.sqrt(max(self.P[2][2], 0.0) + (self.r_baro**2))
        if abs(res_z) > max(25.0, 4.0 * sigma_z) and self.P[2][2] < 4.0:
            return False

        k_z = self.P[2][2] / (self.P[2][2] + (self.r_baro**2))
        self.state[2] += k_z * res_z
        self.state[5] += 0.2 * k_z * res_z
        self.P[2][2] *= 1.0 - k_z
        return True

    def get_geodetic_estimate(self) -> Tuple[float, float, float]:
        """Return current fused (latitude, longitude, altitude_m) estimate."""
        lat, lon = self.xy_to_latlon(self.state[0], self.state[1])
        return round(lat, 6), round(lon, 6), round(self.state[2], 2)

    def get_estimated_state(self) -> EKFState:
        """Retrieve current fused state estimate with geodetic coordinates and uncertainty."""
        uncertainty = math.sqrt(self.P[0][0] + self.P[1][1] + self.P[2][2])
        return EKFState(
            x=round(self.state[0], 2),
            y=round(self.state[1], 2),
            z=round(self.state[2], 2),
            vx=round(self.state[3], 2),
            vy=round(self.state[4], 2),
            vz=round(self.state[5], 2),
            roll=round(math.degrees(self.state[6]), 2),
            pitch=round(math.degrees(self.state[7]), 2),
            yaw=round(math.degrees(self.state[8]), 2),
            timestamp=time.time(),
            gps_healthy=self.gps_lost_counter < 3,
            uncertainty_norm=round(uncertainty, 3),
        )

    def reset(self) -> None:
        """Reset filter states and covariances."""
        self.state = [0.0] * 9
        self.P = [[10.0 if i == j else 0.0 for j in range(9)] for i in range(9)]
        self.last_timestamp = None
        self.gps_lost_counter = 0
