"""
drone_publisher.py
────────────────────────────────────────────────────────
Simulates a drone in flight and publishes live telemetry
data to AWS IoT Core or local Mosquitto via MQTT.

Features:
- 6-DoF flight dynamics (Pitch, Roll, Yaw, Motor RPMs)
- 4S LiPo battery simulation (Voltage, Current, Temp)
- Waypoint mission pathing and auto Return-to-Home
- Configurable fault injection (GPS Jump, Rotor Stall, Battery Runaway)

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import argparse
import json
import logging
import os
import signal
import ssl
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DronePublisher")

import paho.mqtt.client as mqtt
from config import (
    AWS_IOT_ENDPOINT,
    CERT_FILE,
    DRONE_ID,
    KEY_FILE,
    MQTT_TOPIC,
    ROOT_CA,
    SEND_INTERVAL,
    START_LAT,
    START_LON,
)

try:
    from physics_engine import DronePhysicsEngine, FaultType
except ImportError:
    from .physics_engine import DronePhysicsEngine, FaultType  # type: ignore[no-redef]

_repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
if _repo_root not in sys.path:
    sys.path.append(_repo_root)

OfflineTelemetrySpooler: Any
try:
    from telemetry_proto.edge_spool import OfflineTelemetrySpooler as _EdgeSpooler

    OfflineTelemetrySpooler = _EdgeSpooler
except ImportError:
    OfflineTelemetrySpooler = None


# ── Drone Simulator Wrapper ────────────────────────
class DroneSimulator:
    """High-fidelity simulator wrapper with 6-DoF physics."""

    def __init__(self, start_lat: float = START_LAT, start_lon: float = START_LON) -> None:
        self.engine = DronePhysicsEngine(start_lat=start_lat, start_lon=start_lon)

    @property
    def flight_mode(self) -> str:
        return self.engine.flight_mode.value

    @property
    def altitude(self) -> float:
        return self.engine.alt

    @property
    def speed(self) -> float:
        return self.engine.g_speed

    @property
    def battery(self) -> float:
        return self.engine.battery_pct

    def inject_fault(self, fault_name: str) -> None:
        try:
            fault_enum = FaultType(fault_name.upper())
            self.engine.inject_fault(fault_enum)
            logger.warning(f"Injected fault into drone: {fault_enum.value}")
        except ValueError:
            logger.error(f"Unknown fault type: {fault_name}")

    def update(self) -> Dict[str, Any]:
        """Advance physics and return serialized telemetry dictionary."""
        state = self.engine.step(dt=float(SEND_INTERVAL))

        return {
            "drone_id": DRONE_ID,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "seq": state.telemetry_seq,
            "latitude": state.latitude,
            "longitude": state.longitude,
            "altitude_m": state.altitude_m,
            "vertical_speed_mps": state.vertical_speed_mps,
            "speed_kmh": state.ground_speed_kmh,
            "heading_deg": state.heading_deg,
            "pitch_deg": state.pitch_deg,
            "roll_deg": state.roll_deg,
            "yaw_rate_dps": state.yaw_rate_dps,
            "motor_rpms": state.motor_rpms,
            "battery_pct": state.battery_pct,
            "battery_voltage_v": state.battery_voltage_v,
            "battery_current_a": state.battery_current_a,
            "battery_temp_c": state.battery_temp_c,
            "flight_mode": state.flight_mode.value,
            "status": state.status,
            "active_fault": state.active_fault.value,
        }


# ── MQTT Callbacks ────────────────────────────────
def on_connect(client: mqtt.Client, userdata: Any, flags: Dict[str, Any], rc: int) -> None:
    if rc == 0:
        logger.info("Connected to MQTT Broker successfully")
    else:
        logger.error(f"MQTT Connection failed with return code: {rc}")


def on_publish(client: mqtt.Client, userdata: Any, mid: int) -> None:
    pass


def on_disconnect(client: mqtt.Client, userdata: Any, rc: int) -> None:
    logger.warning(f"Disconnected from MQTT broker (rc={rc})")


# ── Setup MQTT ────────────────────────────────────
def setup_mqtt(use_tls: bool = True) -> mqtt.Client:
    """Configure Paho MQTT client supporting both AWS IoT Core mTLS and local testing."""
    client = mqtt.Client(client_id=DRONE_ID)
    client.on_connect = on_connect
    client.on_publish = on_publish
    client.on_disconnect = on_disconnect

    if (
        use_tls
        and os.path.exists(ROOT_CA)
        and os.path.exists(CERT_FILE)
        and os.path.exists(KEY_FILE)
    ):
        logger.info("Enabling mTLS with client certificates")
        client.tls_set(
            ca_certs=ROOT_CA,
            certfile=CERT_FILE,
            keyfile=KEY_FILE,
            tls_version=ssl.PROTOCOL_TLSv1_2,
        )
    else:
        logger.info("Starting in standard MQTT mode without TLS (local mode)")

    return client


def publish_with_spool(
    client: mqtt.Client,
    topic: str,
    payload: Dict[str, Any],
    spooler: Optional[Any] = None,
) -> bool:
    """Publish JSON payload over MQTT, spooling to disk on failure and flushing backlog on success."""
    try:
        info = client.publish(topic, json.dumps(payload), qos=1)
        rc = getattr(info, "rc", 0)
        if rc == 0:
            if spooler is not None and spooler.enabled and spooler.pending_count() > 0:
                spooler.flush(
                    lambda t, p: getattr(client.publish(t, json.dumps(p), qos=1), "rc", 0) == 0
                )
            return True
    except Exception as exc:
        logger.warning(f"MQTT publish failed, spooling frame offline: {exc}")

    if spooler is not None and spooler.enabled:
        spooler.enqueue(topic, payload)
    return False


# ── Main ──────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(description="Drone Telemetry Publisher with 6-DoF Physics")
    parser.add_argument(
        "--fault",
        type=str,
        choices=["none", "gps_jump", "rotor_stall", "battery_runaway", "geofence_breach"],
        default="none",
        help="Inject fault into flight",
    )
    parser.add_argument(
        "--interval", type=int, default=SEND_INTERVAL, help="Publish interval in seconds"
    )
    parser.add_argument(
        "--local", action="store_true", help="Connect to local Mosquitto broker on localhost:1883"
    )
    args = parser.parse_args()

    endpoint = "localhost" if args.local else AWS_IOT_ENDPOINT
    port = 1883 if args.local else int(os.environ.get("MQTT_PORT", "8883"))
    env_tls = os.environ.get("USE_TLS", "true").lower() == "true"
    use_tls = False if args.local else env_tls

    spooler = OfflineTelemetrySpooler() if OfflineTelemetrySpooler else None
    running = True

    def _handle_shutdown(signum: int, _frame: Any) -> None:
        nonlocal running
        logger.info(f"Received signal {signum}, shutting down drone publisher...")
        running = False

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)

    logger.info("Drone Telemetry Publisher Starting...")
    logger.info(f"Target: {endpoint}:{port} | DroneID: {DRONE_ID} | Interval: {args.interval}s")

    drone = DroneSimulator()
    if args.fault != "none":
        drone.inject_fault(args.fault)

    client = setup_mqtt(use_tls=use_tls)

    try:
        connected = False
        delay = 1
        max_delay = 30

        while running and not connected:
            try:
                logger.info(f"Connecting to broker at {endpoint}:{port}...")
                client.connect(endpoint, port=port, keepalive=60)
                connected = True
            except Exception as e:
                logger.error(f"Connection failed: {e}. Retrying in {delay}s...")
                if spooler and spooler.enabled:
                    spooler.enqueue(MQTT_TOPIC, drone.update())
                time.sleep(delay)
                delay = min(delay * 2, max_delay)

        if connected:
            client.loop_start()

        while running:
            telemetry = drone.update()
            publish_with_spool(client, MQTT_TOPIC, telemetry, spooler=spooler)

            logger.info(
                f"Seq={telemetry['seq']} | Mode={telemetry['flight_mode']} | "
                f"GPS=({telemetry['latitude']}, {telemetry['longitude']}) | "
                f"Alt={telemetry['altitude_m']}m | Speed={telemetry['speed_kmh']}km/h | "
                f"Batt={telemetry['battery_pct']}% ({telemetry['battery_voltage_v']}V, {telemetry['battery_temp_c']}°C)"
            )

            time.sleep(args.interval)

    except KeyboardInterrupt:
        logger.info("Stopping drone publisher...")
    finally:
        if hasattr(client, "loop_stop"):
            client.loop_stop()
        if hasattr(client, "disconnect"):
            client.disconnect()
        logger.info("Disconnected cleanly.")


if __name__ == "__main__":
    main()
