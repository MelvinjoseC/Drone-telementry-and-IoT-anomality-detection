"""
models.py
─────────────────────────────────────────────────────────────────────────────
Pydantic Schemas for Telemetry REST and WebSocket API.
─────────────────────────────────────────────────────────────────────────────
"""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class DroneTelemetryInput(BaseModel):
    drone_id: str = Field(..., examples=["DRONE-001"])
    timestamp: str = Field(..., examples=["2026-09-02T09:00:00Z"])
    latitude: float = Field(..., ge=-90.0, le=90.0, examples=[37.7749])
    longitude: float = Field(..., ge=-180.0, le=180.0, examples=[-122.4194])
    altitude_m: float = Field(..., ge=-50.0, le=10000.0, examples=[120.0])
    speed_kmh: float = Field(..., ge=0.0, le=300.0, examples=[45.5])
    vertical_speed_mps: Optional[float] = Field(0.0, examples=[0.5])
    heading_deg: Optional[float] = Field(0.0, ge=0.0, le=360.0, examples=[180.0])
    pitch_deg: Optional[float] = Field(0.0, examples=[2.1])
    roll_deg: Optional[float] = Field(0.0, examples=[-1.5])
    yaw_rate_dps: Optional[float] = Field(0.0, examples=[0.0])
    motor_rpms: Optional[List[float]] = Field(
        default_factory=list, examples=[[5500.0, 5500.0, 5500.0, 5500.0]]
    )
    battery_pct: float = Field(..., ge=0.0, le=100.0, examples=[85.0])
    battery_voltage_v: Optional[float] = Field(15.2, examples=[15.2])
    battery_current_a: Optional[float] = Field(12.5, examples=[12.5])
    battery_temp_c: Optional[float] = Field(32.0, examples=[32.0])
    flight_mode: Optional[str] = Field("AUTO", examples=["AUTO"])
    status: Optional[str] = Field("flying", examples=["flying"])
    active_fault: Optional[str] = Field("NONE", examples=["NONE"])
    state_of_health_pct: Optional[float] = Field(98.5, examples=[98.5])
    internal_resistance_mohm: Optional[float] = Field(18.2, examples=[18.2])
    thermal_runaway_risk: Optional[float] = Field(0.0, examples=[0.0])
    remaining_flight_sec: Optional[float] = Field(1200.0, examples=[1200.0])


class SensorReadingInput(BaseModel):
    device_id: str = Field(..., examples=["RaspberryPi-Sensor-01"])
    timestamp: str = Field(..., examples=["2026-09-02T09:00:00Z"])
    temperature: float = Field(..., ge=-50.0, le=120.0, examples=[24.5])
    humidity: float = Field(..., ge=0.0, le=100.0, examples=[55.0])
    pressure: float = Field(..., ge=700.0, le=1200.0, examples=[1013.25])
    unit_temp: Optional[str] = Field("Celsius", examples=["Celsius"])
    unit_press: Optional[str] = Field("hPa", examples=["hPa"])
    status: Optional[str] = Field("ok", examples=["ok"])


class FaultInjectionRequest(BaseModel):
    fault_type: str = Field(..., examples=["gps_jump"])
    duration_seconds: Optional[int] = Field(10, ge=1, le=300, examples=[10])


class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str = "2.5.0"
    service: str = "drone-iot-telemetry-gateway"
    uptime_seconds: float
    active_websockets: int
    total_drone_frames_ingested: int
    total_sensor_frames_ingested: int
    total_anomalies_detected: int


class IngestResponse(BaseModel):
    status: str = "acknowledged"
    message_id: str
    is_anomaly: bool
    anomalies: List[Dict[str, Any]] = Field(default_factory=list)
