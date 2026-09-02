#!/usr/bin/env python3
"""
iot_cli.py
─────────────────────────────────────────────────────────────────────────────
Drone Fleet & IoT Telemetry Operator CLI Tool.

Commands:
- drone-fly          : Start simulated flight mission with live terminal telemetry
- sensor-stream      : Stream sensor telemetry with live multi-tier anomaly alarms
- gateway-health     : Check FastAPI telemetry gateway health and metrics
- broker-ping        : Test connectivity to AWS IoT Core or local Mosquitto
─────────────────────────────────────────────────────────────────────────────
"""

import argparse
from datetime import datetime, timezone
import json
import os
import random
import socket
import sys
import time

# Ensure safe terminal encoding on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add directories to sys.path for direct imports
root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
drone_sim_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "device-simulator")
iot_engine_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "engine")

for d in [root_dir, drone_sim_dir, iot_engine_dir]:
    if d not in sys.path:
        sys.path.append(d)

try:
    import urllib.request
except ImportError:
    pass


def print_banner() -> None:
    print("=" * 75)
    print(">> DRONE FLEET & IoT TELEMETRY OPERATOR CLI v2.0 <<")
    print("=" * 75)


# ── Command: drone fly ────────────────────────────
def cmd_drone_fly(args: argparse.Namespace) -> None:
    print_banner()
    from physics_engine import DronePhysicsEngine, FaultType

    print(f"[*] Initializing flight simulation for drone '{args.drone_id}'...")
    print(f"[*] Cruise Speed: {args.speed} km/h | Target Altitude: {args.altitude} m")
    print("-" * 75)
    print(f"{'SEQ':<5} | {'MODE':<10} | {'ALT(m)':<8} | {'SPD(km/h)':<10} | {'BATT(%)':<8} | {'STATUS':<15}")
    print("-" * 75)

    engine = DronePhysicsEngine(
        target_altitude=args.altitude, cruise_speed=args.speed
    )

    if args.fault and args.fault.upper() != "NONE":
        try:
            f_enum = FaultType(args.fault.upper())
            engine.inject_fault(f_enum)
            print(f"[!] ACTIVE FAULT INJECTED: {f_enum.value}")
        except ValueError:
            print(f"[X] Unknown fault: {args.fault}")

    for _ in range(args.steps):
        state = engine.step(dt=1.0)
        print(
            f"{state.telemetry_seq:<5} | "
            f"{state.flight_mode.value:<10} | "
            f"{state.altitude_m:<8.1f} | "
            f"{state.ground_speed_kmh:<10.1f} | "
            f"{state.battery_pct:<8.1f} | "
            f"{state.status:<15}"
        )
        time.sleep(args.delay)

    print("-" * 75)
    print("[*] Flight mission simulation run completed.")


# ── Command: sensor stream ────────────────────────
def cmd_sensor_stream(args: argparse.Namespace) -> None:
    print_banner()
    from anomaly_detector import CompositeAnomalyDetector

    detector = CompositeAnomalyDetector()
    print(f"[*] Streaming synthetic readings for device '{args.device_id}' ({args.count} samples)...")
    print("-" * 75)
    print(f"{'TIME':<10} | {'TEMP(C)':<10} | {'HUMI(%)':<10} | {'PRESS(hPa)':<12} | {'STATUS'}")
    print("-" * 75)

    for i in range(args.count):
        t = round(random.uniform(22.0, 31.0), 2)
        h = round(random.uniform(45.0, 70.0), 2)
        p = round(random.uniform(1010.0, 1022.0), 2)

        if args.inject_anomalies and i % 5 == 4:
            t = 48.5

        reading = {
            "device_id": args.device_id,
            "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
            "temperature": t,
            "humidity": h,
            "pressure": p,
        }

        anomalies = detector.analyze(reading)
        status_str = "NORMAL"
        if anomalies:
            status_str = f"[ANOMALY] {','.join(a.anomaly_type for a in anomalies)}"

        now_str = datetime.now().strftime("%H:%M:%S")
        print(f"{now_str:<10} | {t:<10.2f} | {h:<10.2f} | {p:<12.2f} | {status_str}")
        time.sleep(args.delay)

    print("-" * 75)
    print("[*] Sensor streaming session finished.")


# ── Command: gateway health ───────────────────────
def cmd_gateway_health(args: argparse.Namespace) -> None:
    print_banner()
    url = f"{args.url}/healthz"
    if not (url.startswith("http://") or url.startswith("https://")):
        print(f"[X] Invalid URL schema: {url}")
        return

    print(f"[*] Probing Gateway Health at {url}...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "IoT-CLI/2.0"})
        with urllib.request.urlopen(req, timeout=5) as response:  # nosec B310
            if response.status == 200:
                data = json.loads(response.read().decode("utf-8"))
                print("[+] Gateway is ONLINE and HEALTHY:")
                print(json.dumps(data, indent=2))
            else:
                print(f"[X] Gateway returned non-200 status: {response.status}")
    except Exception as e:
        print(f"[X] Gateway probe failed: {e}")
        print("    Ensure FastAPI gateway is running (`uvicorn services.api_gateway.main:app`)")


# ── Command: broker ping ──────────────────────────
def cmd_broker_ping(args: argparse.Namespace) -> None:
    print_banner()
    print(f"[*] Testing TCP connectivity to MQTT broker at {args.host}:{args.port}...")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(5.0)
    try:
        start = time.time()
        s.connect((args.host, args.port))
        latency = (time.time() - start) * 1000.0
        print(f"[+] SUCCESS: Connected to {args.host}:{args.port} (Round-trip Latency: {latency:.2f}ms)")
    except Exception as e:
        print(f"[X] Connection to broker failed: {e}")
    finally:
        s.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Drone Fleet & IoT Telemetry Operator CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # drone fly
    p_fly = subparsers.add_parser("drone-fly", help="Simulate a live drone flight mission")
    p_fly.add_argument("--drone-id", default="DRONE-001", help="Drone Identifier")
    p_fly.add_argument("--altitude", type=float, default=120.0, help="Target Altitude (m)")
    p_fly.add_argument("--speed", type=float, default=45.0, help="Cruise Speed (km/h)")
    p_fly.add_argument("--steps", type=int, default=15, help="Number of telemetry steps to simulate")
    p_fly.add_argument("--delay", type=float, default=0.5, help="Delay between steps in seconds")
    p_fly.add_argument(
        "--fault",
        choices=["none", "gps_jump", "rotor_stall", "battery_runaway", "geofence_breach"],
        default="none",
        help="Inject fault",
    )

    # sensor stream
    p_sensor = subparsers.add_parser("sensor-stream", help="Stream environmental sensor telemetry")
    p_sensor.add_argument("--device-id", default="RaspberryPi-Sensor-01", help="Device ID")
    p_sensor.add_argument("--count", type=int, default=15, help="Number of samples to stream")
    p_sensor.add_argument("--delay", type=float, default=0.5, help="Delay between samples")
    p_sensor.add_argument("--inject-anomalies", action="store_true", help="Inject periodic anomalies")

    # gateway health
    p_health = subparsers.add_parser("gateway-health", help="Check FastAPI Gateway health")
    p_health.add_argument("--url", default="http://localhost:8000", help="Gateway URL")

    # broker ping
    p_ping = subparsers.add_parser("broker-ping", help="Ping MQTT Broker")
    p_ping.add_argument("--host", default="localhost", help="Broker host")
    p_ping.add_argument("--port", type=int, default=1883, help="Broker port")

    args = parser.parse_args()

    if args.command == "drone-fly":
        cmd_drone_fly(args)
    elif args.command == "sensor-stream":
        cmd_sensor_stream(args)
    elif args.command == "gateway-health":
        cmd_gateway_health(args)
    elif args.command == "broker-ping":
        cmd_broker_ping(args)


if __name__ == "__main__":
    main()
