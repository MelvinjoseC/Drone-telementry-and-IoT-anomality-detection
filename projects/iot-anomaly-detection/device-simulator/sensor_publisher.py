"""
sensor_publisher.py
────────────────────────────────────────────────────────
Reads (or simulates) temperature, humidity, and pressure
sensor data and publishes to AWS IoT Core or local Mosquitto.

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import argparse
import json
import logging
import os
import random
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
logger = logging.getLogger("SensorPublisher")

import importlib.util

import paho.mqtt.client as mqtt

_repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
if _repo_root not in sys.path:
    sys.path.append(_repo_root)

OfflineTelemetrySpooler: Any
try:
    from telemetry_proto.edge_spool import OfflineTelemetrySpooler as _EdgeSpooler

    OfflineTelemetrySpooler = _EdgeSpooler
except ImportError:
    OfflineTelemetrySpooler = None

_local_cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.py")
if os.path.exists(_local_cfg_path):
    _spec = importlib.util.spec_from_file_location("iot_sensor_config", _local_cfg_path)
    if _spec is not None and _spec.loader is not None:
        _cfg_module = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_cfg_module)
        AWS_IOT_ENDPOINT = _cfg_module.AWS_IOT_ENDPOINT
        CERT_FILE = _cfg_module.CERT_FILE
        DEVICE_NAME = _cfg_module.DEVICE_NAME
        KEY_FILE = _cfg_module.KEY_FILE
        MQTT_TOPIC = _cfg_module.MQTT_TOPIC
        ROOT_CA = _cfg_module.ROOT_CA
        SEND_INTERVAL = _cfg_module.SEND_INTERVAL
else:
    from config import (
        AWS_IOT_ENDPOINT,
        CERT_FILE,
        DEVICE_NAME,
        KEY_FILE,
        MQTT_TOPIC,
        ROOT_CA,
        SEND_INTERVAL,
    )

# Set to True if running on real Raspberry Pi with DHT sensor
USE_REAL_SENSOR = False

if USE_REAL_SENSOR:
    try:
        import Adafruit_DHT

        SENSOR = Adafruit_DHT.DHT22
        SENSOR_PIN = 17
    except ImportError:
        logger.warning("Adafruit_DHT library not found, falling back to simulated sensor.")
        USE_REAL_SENSOR = False


# ── Sensor reading ────────────────────────────────
def read_sensors() -> Optional[Dict[str, Any]]:
    """Read from real hardware OR simulate data with periodic anomalies."""
    tick: int = getattr(read_sensors, "tick", 0) + 1
    setattr(read_sensors, "tick", tick)

    if USE_REAL_SENSOR:
        humidity, temperature = Adafruit_DHT.read_retry(SENSOR, SENSOR_PIN)
        pressure = round(random.uniform(1000, 1020), 2)
        if humidity is None or temperature is None:
            return None
    else:
        # Simulate baseline readings
        temperature = round(random.uniform(20, 32), 2)
        humidity = round(random.uniform(40, 75), 2)
        pressure = round(random.uniform(1000, 1025), 2)

    # Periodic anomaly injection every ~10 readings
    if tick % 10 == 0:
        anomaly_type = random.choice(["high_temp", "low_humi", "high_press"])
        if anomaly_type == "high_temp":
            temperature = round(random.uniform(42, 50), 2)
            logger.warning("Anomaly injected: High temperature")
        elif anomaly_type == "low_humi":
            humidity = round(random.uniform(5, 12), 2)
            logger.warning("Anomaly injected: Low humidity")
        else:
            pressure = round(random.uniform(1085, 1100), 2)
            logger.warning("Anomaly injected: High pressure")

    return {
        "device_id": DEVICE_NAME,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "temperature": temperature,
        "humidity": humidity,
        "pressure": pressure,
        "unit_temp": "Celsius",
        "unit_press": "hPa",
        "status": "ok",
    }


# ── MQTT Callbacks ────────────────────────────────
def on_connect(client: mqtt.Client, userdata: Any, flags: Dict[str, Any], rc: int) -> None:
    if rc == 0:
        logger.info("Connected to MQTT Broker successfully")
    else:
        logger.error(f"Connection failed with code: {rc}")


def on_disconnect(client: mqtt.Client, userdata: Any, rc: int) -> None:
    logger.warning(f"Disconnected from MQTT broker (rc={rc})")


# ── Setup MQTT ────────────────────────────────────
def setup_mqtt(use_tls: bool = True) -> mqtt.Client:
    """Configure Paho MQTT client supporting mutual TLS or local broker."""
    client = mqtt.Client(client_id=DEVICE_NAME)
    client.on_connect = on_connect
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
    """Publish sensor JSON payload over MQTT, spooling on failure and flushing backlog on success."""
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
        logger.warning(f"Sensor MQTT publish failed, spooling offline: {exc}")

    if spooler is not None and spooler.enabled:
        spooler.enqueue(topic, payload)
    return False


# ── Main ──────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(description="IoT Environmental Sensor Publisher")
    parser.add_argument(
        "--interval", type=int, default=SEND_INTERVAL, help="Send interval in seconds"
    )
    parser.add_argument(
        "--local", action="store_true", help="Connect to local Mosquitto on localhost:1883"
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
        logger.info(f"Received signal {signum}, shutting down sensor publisher...")
        running = False

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)

    logger.info("IoT Anomaly Detection Publisher Starting...")
    logger.info(
        f"Target: {endpoint}:{port} | Device: {DEVICE_NAME} | Mode: {'Real Sensor' if USE_REAL_SENSOR else 'Simulation'}"
    )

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
                reading = read_sensors()
                if reading is not None and spooler and spooler.enabled:
                    spooler.enqueue(MQTT_TOPIC, reading)
                time.sleep(delay)
                delay = min(delay * 2, max_delay)

        if connected:
            client.loop_start()

        while running:
            data = read_sensors()
            if data is None:
                logger.warning("Sensor read failed, skipping reading")
                time.sleep(args.interval)
                continue

            publish_with_spool(client, MQTT_TOPIC, data, spooler=spooler)

            logger.info(
                f"Published reading: Temp={data['temperature']}°C, "
                f"Humi={data['humidity']}%, Press={data['pressure']} hPa on {MQTT_TOPIC}"
            )

            time.sleep(args.interval)

    except KeyboardInterrupt:
        logger.info("Stopping publisher...")
    finally:
        if hasattr(client, "loop_stop"):
            client.loop_stop()
        if hasattr(client, "disconnect"):
            client.disconnect()
        logger.info("Disconnected cleanly.")


if __name__ == "__main__":
    main()
