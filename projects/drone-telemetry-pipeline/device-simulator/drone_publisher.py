"""
drone_publisher.py
────────────────────────────────────────────────────────
Simulates a drone in flight and publishes live telemetry
data to AWS IoT Core via MQTT.

Simulated data: GPS position, altitude, speed,
                heading, battery %, flight mode

Run on: Raspberry Pi OR any Python machine
Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import json
import time
import ssl
import math
import random
import datetime
import logging
from typing import Any, Dict
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("DronePublisher")

import paho.mqtt.client as mqtt
from config import (
    AWS_IOT_ENDPOINT, MQTT_TOPIC, DRONE_ID,
    ROOT_CA, CERT_FILE, KEY_FILE,
    SEND_INTERVAL, START_LAT, START_LON
)

# ── Flight simulation state ───────────────────────
class DroneSimulator:
    def __init__(self) -> None:
        """Initialize simulator state with default values."""
        self.lat: float = START_LAT
        self.lon: float = START_LON
        self.altitude: float = 0.0          # meters
        self.speed: float = 0.0          # km/h
        self.heading: float = 0.0          # degrees
        self.battery: float = 100.0          # percentage
        self.flight_mode: str = "TAKEOFF"
        self.tick: int = 0

    def update(self) -> Dict[str, Any]:
        """
        Simulate realistic drone flight parameters for each tick.
        
        Returns:
            Dict[str, Any]: Telemetry payload dictionary.
        """
        self.tick += 1

        # ── Flight phases ─────────────────────────
        if self.tick <= 5:
            # Takeoff phase
            self.flight_mode = "TAKEOFF"
            self.altitude    = min(self.altitude + 20, 100)
            self.speed       = min(self.speed + 5, 20)

        elif self.tick <= 50:
            # Cruise phase — moving in a pattern
            self.flight_mode = "AUTO"
            self.altitude    = 100 + random.uniform(-5, 5)
            self.speed       = 45 + random.uniform(-5, 5)
            self.heading     = (self.tick * 7) % 360

            # Move GPS position
            rad = math.radians(self.heading)
            self.lat += math.cos(rad) * 0.0001
            self.lon += math.sin(rad) * 0.0001

        elif self.tick <= 60:
            # Landing phase
            self.flight_mode = "LANDING"
            self.altitude    = max(self.altitude - 10, 0)
            self.speed       = max(self.speed - 5, 0)

        else:
            # Reset for next loop
            self.tick     = 0
            self.battery  = 100
            self.altitude = 0
            self.speed    = 0
            self.flight_mode = "TAKEOFF"
            logger.info("New flight cycle started")

        # ── Battery drain ─────────────────────────
        if self.flight_mode != "TAKEOFF":
            self.battery = max(self.battery - 0.3, 0)

        return {
            "drone_id"    : DRONE_ID,
            "timestamp"   : datetime.datetime.utcnow().isoformat() + "Z",
            "latitude"    : round(self.lat, 6),
            "longitude"   : round(self.lon, 6),
            "altitude_m"  : round(self.altitude, 2),
            "speed_kmh"   : round(self.speed, 2),
            "heading_deg" : round(self.heading, 1),
            "battery_pct" : round(self.battery, 1),
            "flight_mode" : self.flight_mode,
            "status"      : "flying" if self.altitude > 0 else "grounded"
        }

# ── MQTT Callbacks ────────────────────────────────
def on_connect(client: mqtt.Client, userdata: Any, flags: Dict[str, Any], rc: int) -> None:
    """Callback triggered when client connects to AWS IoT Core."""
    if rc == 0:
        logger.info("Connected to AWS IoT Core successfully")
    else:
        logger.error("Connection failed with code: %d", rc)

def on_publish(client: mqtt.Client, userdata: Any, mid: int) -> None:
    """Callback triggered when message is published."""
    pass  # silent on publish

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
    client = mqtt.Client(client_id=DRONE_ID)
    client.on_connect    = on_connect
    client.on_publish    = on_publish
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
    logger.info("Drone Telemetry Publisher Starting...")
    logger.info("Configuration: DroneID=%s, Endpoint=%s, Topic=%s, Interval=%ds", 
                DRONE_ID, AWS_IOT_ENDPOINT, MQTT_TOPIC, SEND_INTERVAL)

    drone  = DroneSimulator()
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
            telemetry    = drone.update()
            payload_json = json.dumps(telemetry)
            client.publish(MQTT_TOPIC, payload_json, qos=1)

            logger.info("Published telemetry: Mode=%s, GPS=%.6f,%.6f, Alt=%.2fm, Battery=%.1f%%", 
                        telemetry['flight_mode'], telemetry['latitude'], telemetry['longitude'], 
                        telemetry['altitude_m'], telemetry['battery_pct'])

            time.sleep(SEND_INTERVAL)

    except KeyboardInterrupt:
        logger.info("Stopping drone publisher...")
        client.loop_stop()
        client.disconnect()
        logger.info("Disconnected cleanly.")

if __name__ == "__main__":
    main()
