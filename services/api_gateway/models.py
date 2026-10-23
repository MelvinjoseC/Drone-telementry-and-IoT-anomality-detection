"""
models.py
─────────────────────────────────────────────────────────────────────────────
Pydantic Schemas for Telemetry REST and WebSocket API.
─────────────────────────────────────────────────────────────────────────────
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DroneTelemetryInput(BaseModel):
    drone_id: str = Field(..., example="DRONE-001")
    timestamp: str = Field(..., example="2026-09-02T09:00:00Z")
    latitude: float = Field(..., ge=-90.0, le=90.0, example=37.7749)
    longitude: float = Field(..., ge=-180.0, le=180.0, example=-122.4194)
    altitude_m: float = Field(..., ge=-50.0, le=10000.0, example=120.0)
    speed_kmh: float = Field(..., ge=0.0, le=300.0, example=45.5)
    vertical_speed_mps: Optional[float] = Field(0.0, example=0.5)
    heading_deg: Optional[float] = Field(0.0, ge=0.0, le=360.0, example=180.0)
    pitch_deg: Optional[float] = Field(0.0, example=2.1)
    roll_deg: Optional[float] = Field(0.0, example=-1.5)
    yaw_rate_dps: Optional[float] = Field(0.0, example=0.0)
    motor_rpms: Optional[List[float]] = Field(default_factory=list, example=[5500.0, 5500.0, 5500.0, 5500.0])
    battery_pct: float = Field(..., ge=0.0, le=100.0, example=85.0)
    battery_voltage_v: Optional[float] = Field(15.2, example=15.2)
    battery_current_a: Optional[float] = Field(12.5, example=12.5)
    battery_temp_c: Optional[float] = Field(32.0, example=32.0)
    flight_mode: Optional[str] = Field("AUTO", example="AUTO")
    status: Optional[str] = Field("flying", example="flying")
    active_fault: Optional[str] = Field("NONE", example="NONE")
    state_of_health_pct: Optional[float] = Field(98.5, example=98.5)
    internal_resistance_mohm: Optional[float] = Field(18.2, example=18.2)
    thermal_runaway_risk: Optional[float] = Field(0.0, example=0.0)
    remaining_flight_sec: Optional[float] = Field(1200.0, example=1200.0)


class SensorReadingInput(BaseModel):
    device_id: str = Field(..., example="RaspberryPi-Sensor-01")
    timestamp: str = Field(..., example="2026-09-02T09:00:00Z")
    temperature: float = Field(..., ge=-50.0, le=120.0, example=24.5)
    humidity: float = Field(..., ge=0.0, le=100.0, example=55.0)
    pressure: float = Field(..., ge=700.0, le=1200.0, example=1013.25)
    unit_temp: Optional[str] = Field("Celsius", example="Celsius")
    unit_press: Optional[str] = Field("hPa", example="hPa")
    status: Optional[str] = Field("ok", example="ok")


class FaultInjectionRequest(BaseModel):
    fault_type: str = Field(..., example="gps_jump")
    duration_seconds: Optional[int] = Field(10, example=10)


class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str = "2.0.0"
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
