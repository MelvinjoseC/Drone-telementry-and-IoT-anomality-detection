# Technical Specification: Coordinate Frames, Dynamics & Data Dictionary

## 1. Spatial Coordinate Reference Frames

The Drone Telemetry Platform utilizes three standard aerospace coordinate systems:

### 1.1 WGS-84 Geodetic Frame $(\phi, \lambda, h)$
- **Latitude $(\phi)$**: Expressed in decimal degrees ($[-90.0, +90.0]$). North positive.
- **Longitude $(\lambda)$**: Expressed in decimal degrees ($[-180.0, +180.0]$). East positive.
- **Altitude $(h)$**: Height Above Ground Level (AGL) or WGS-84 ellipsoid height in meters.

### 1.2 Local Tangent Plane: North-East-Down (NED) $(x, y, z)$
Used by the Extended Kalman Filter (EKF) and Swarm Collision Engine for Euclidean spatial calculations:
- **X-axis**: Points True North (meters).
- **Y-axis**: Points True East (meters).
- **Z-axis**: Points downward towards Earth center (Down positive in standard NED, or Up positive for Altitude AGL).

Conversion from Geodetic $(\phi, \lambda)$ to local $(x, y)$ tangent at reference $(\phi_0, \lambda_0)$:
$$x = R_{\text{earth}} \cdot (\phi - \phi_0) \cdot \frac{\pi}{180}$$
$$y = R_{\text{earth}} \cdot (\lambda - \lambda_0) \cdot \cos\left(\frac{\phi + \phi_0}{2} \cdot \frac{\pi}{180}\right) \cdot \frac{\pi}{180}$$
Where $R_{\text{earth}} = 6,371,000 \text{ meters}$.

### 1.3 Body-Fixed Frame: Forward-Right-Down (FRD)
Rotations from Body to Earth frame are governed by Tait-Bryan Euler angles:
- **Roll $(\phi)$**: Bank rotation around longitudinal X-axis (degrees or radians).
- **Pitch $(\theta)$**: Elevation rotation around lateral Y-axis.
- **Yaw $(\psi)$**: Heading azimuth rotation around vertical Z-axis ($[0^\circ, 360^\circ)$).

---

## 2. Telemetry Schema Data Dictionary

| Field Name | Type | Unit | Range | Description |
| :--- | :--- | :--- | :--- | :--- |
| `drone_id` | String | - | 1-32 chars | Unique ICAO / FAA Remote ID aircraft identifier |
| `timestamp` | ISO-8601 | UTC | - | Telemetry transmission timestamp |
| `latitude` | Float64 | Degrees | $[-90, 90]$ | WGS-84 latitude |
| `longitude` | Float64 | Degrees | $[-180, 180]$ | WGS-84 longitude |
| `altitude_m` | Float32 | Meters | $[0, 10000]$ | Altitude Above Ground Level (AGL) |
| `vertical_speed_mps` | Float32 | m/s | $[-30, +30]$ | Rate of climb / descent |
| `speed_kmh` | Float32 | km/h | $[0, 250]$ | Ground speed |
| `pitch_deg` | Float32 | Degrees | $[-90, +90]$ | Body pitch attitude |
| `roll_deg` | Float32 | Degrees | $[-180, +180]$ | Body roll attitude |
| `motor_rpms` | Float32[4] | RPM | $[0, 12000]$ | 4-quadcopter rotor speeds (M1-M4) |
| `battery_pct` | Float32 | % | $[0, 100]$ | Usable battery state of charge (SoC) |
| `battery_voltage_v` | Float32 | Volts | $[11.0, 16.8]$ | 4S LiPo pack terminal voltage |
| `state_of_health_pct`| Float32 | % | $[0, 100]$ | Battery electrochemical State of Health (SoH) |
| `internal_resistance` | Float32 | m$\Omega$ | $[10, 100]$ | Cell internal impedance ($R_0$) |
| `thermal_runaway_risk`| Float32 | Score | $[0.0, 1.0]$ | Arrhenius thermal runaway risk probability |
| `remaining_flight_sec`| Float32 | Seconds | $[0, 3600]$ | Estimated safe endurance before RTH required |
