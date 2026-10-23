# ADR 0001: Extended Kalman Filter (EKF) for Drone IMU-GPS Sensor Fusion

## Status
**Accepted** (v2.5.0)

## Context
Drones operating in realistic urban and industrial environments frequently encounter GPS multipath errors, momentary signal attenuation (bridges, towers, indoor transitions), and deliberate GPS spoofing. A naive telemetry pipeline that directly trusts raw GPS coordinates experiences discontinuous jumps, altitude spikes, and false-positive geofence breaches.

Furthermore, relying solely on inertial measurement units (IMUs) leads to quadratic position drift over time due to accelerometer bias integration.

## Decision
We implemented a 9-State **Extended Kalman Filter (EKF)** (`DroneExtendedKalmanFilter`) combining:
1. **Prediction Step (IMU)**: High-rate 6-DoF accelerometer ($a_x, a_y, a_z$) and rate gyro ($p, q, r$) kinematic integration forward in time.
2. **Measurement Update (GPS & Barometer)**: Absolute Geodetic position corrections converted to local North-East-Down (NED) Cartesian coordinates.
3. **Innovation Residual Gating**: Chi-square test on measurement residuals ($y = z - Hx$). Measurement updates with innovation distance exceeding safe kinematic thresholds ($> 50\text{m}$ single-step jumps) are rejected as spoofing or multipath outliers.
4. **Dead Reckoning Continuity**: When GPS signals drop below health thresholds, the filter automatically transitions to inertial dead reckoning, providing smooth trajectory estimation and elevated covariance uncertainty flags.

## Consequences
- **Positive**: Eliminates telemetry teleportation jitter, enables robust GPS denial handling, and provides filtered velocity and attitude estimates.
- **Negative**: Adds matrix multiplication computation per frame; mitigated by running state propagation in local tangent planes with optimized Python arithmetic.
