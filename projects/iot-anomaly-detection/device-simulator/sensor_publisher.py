"""
sensor_publisher.py
────────────────────────────────────────────────────────
Reads (or simulates) temperature, humidity, and pressure
sensor data and publishes to AWS IoT Core via MQTT.

Occasionally injects anomalies to test the alert system.

Run on: Raspberry Pi + DHT22 sensor, OR any PC (simulation)
Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import json
import time
import ssl
import random
import datetime
import logging
from typing import Any, Dict, Optional
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("SensorPublisher")

import paho.mqtt.client as mqtt
from config import (
    AWS_IOT_ENDPOINT, MQTT_TOPIC, DEVICE_NAME,
    ROOT_CA, CERT_FILE, KEY_FILE, SEND_INTERVAL
)

# Set to True if running on real Raspberry Pi with DHT sensor
USE_REAL_SENSOR = False

if USE_REAL_SENSOR:
    import Adafruit_DHT
    SENSOR     = Adafruit_DHT.DHT22
    SENSOR_PIN = 17

# ── Sensor reading ────────────────────────────────
def read_sensors() -> Optional[Dict[str, Any]]:
    """
    Read from real hardware OR simulate data.
    Every ~10th reading injects an anomaly to test alerts.
    
    Returns:
        Optional[Dict[str, Any]]: Sensor reading payload or None if reading failed.
    """
    tick: int = getattr(read_sensors, "tick", 0) + 1
    read_sensors.tick = tick

    if USE_REAL_SENSOR:
        humidity, temperature = Adafruit_DHT.read_retry(SENSOR, SENSOR_PIN)
        pressure = round(random.uniform(1000, 1020), 2)  # simulated
        if humidity is None or temperature is None:
            return None
    else:
        # ── Simulate normal readings ──────────────
        temperature = round(random.uniform(20, 32), 2)
        humidity    = round(random.uniform(40, 75), 2)
        pressure    = round(random.uniform(1000, 1025), 2)

    # ── Inject anomaly every ~10 readings ─────────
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
        "device_id"  : DEVICE_NAME,
        "timestamp"  : datetime.datetime.utcnow().isoformat() + "Z",
        "temperature": temperature,
        "humidity"   : humidity,
        "pressure"   : pressure,
        "unit_temp"  : "Celsius",
        "unit_press" : "hPa",
        "status"     : "ok"
    }

# ── MQTT Callbacks ────────────────────────────────
def on_connect(client: mqtt.Client, userdata: Any, flags: Dict[str, Any], rc: int) -> None:
    """Callback triggered when client connects to AWS IoT Core."""
    if rc == 0:
        logger.info("Connected to AWS IoT Core successfully")
    else:
        logger.error("Connection failed with code: %d", rc)

def on_disconnect(client: mqtt.Client, userdata: Any, rc: int) -> None:
    """Callback triggered when client disconnects from AWS IoT Core."""
    logger.warning("Disconnected from AWS IoT Core (rc=%d)", rc)

# ── Setup MQTT ────────────────────────────────────
def setup_mqtt() -> mqtt.Client:
    """
    Configure Paho MQTT client with certificates for mutual authentication TLS.
    
    Returns:
        mqtt.Client: Initialized and configured MQTT client.
    """
    client = mqtt.Client(client_id=DEVICE_NAME)
    client.on_connect    = on_connect
    client.on_disconnect = on_disconnect
    client.tls_set(
        ca_certs    = ROOT_CA,
        certfile    = CERT_FILE,
        keyfile     = KEY_FILE,
        tls_version = ssl.PROTOCOL_TLSv1_2
    )
    return client

# ── Main ──────────────────────────────────────────
def main():
    logger.info("IoT Anomaly Detection Publisher Starting...")
    logger.info("Configuration: Device=%s, Endpoint=%s, Topic=%s, Interval=%ds, Mode=%s", 
                DEVICE_NAME, AWS_IOT_ENDPOINT, MQTT_TOPIC, SEND_INTERVAL, 
                'Real Sensor' if USE_REAL_SENSOR else 'Simulation')

    client = setup_mqtt()

    try:
        # Robust initial connection retry logic
        connected = False
        delay = 1
        max_delay = 60
        
        while not connected:
            try:
                logger.info("Connecting to AWS IoT Core at %s:8883...", AWS_IOT_ENDPOINT)
                client.connect(AWS_IOT_ENDPOINT, port=8883, keepalive=60)
                connected = True
            except Exception as e:
                logger.error("Initial connection failed: %s. Retrying in %ds...", e, delay)
                time.sleep(delay)
                delay = min(delay * 2, max_delay)

        client.loop_start()

        while True:
            data = read_sensors()
            if data is None:
                logger.warning("Sensor read failed, skipping reading")
                time.sleep(SEND_INTERVAL)
                continue

            payload_json = json.dumps(data)
            client.publish(MQTT_TOPIC, payload_json, qos=1)

            logger.info("Published reading: Temp=%.2f°C, Humi=%.2f%%, Press=%.2f hPa on topic %s", 
                        data['temperature'], data['humidity'], data['pressure'], MQTT_TOPIC)

            time.sleep(SEND_INTERVAL)

    except KeyboardInterrupt:
        logger.info("Stopping publisher...")
        client.loop_stop()
        client.disconnect()
        logger.info("Disconnected cleanly.")

if __name__ == "__main__":
    main()
