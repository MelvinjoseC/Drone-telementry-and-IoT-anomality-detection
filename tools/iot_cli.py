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
import json
import os
import random
import socket
import sys
import time
from datetime import datetime, timezone

# Ensure safe terminal encoding on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add directories to sys.path for direct imports
root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
drone_sim_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "device-simulator")
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")
iot_engine_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "engine")
gateway_dir = os.path.join(root_dir, "services", "api_gateway")

for d in [root_dir, drone_sim_dir, drone_engine_dir, iot_engine_dir, gateway_dir]:
    if d not in sys.path:
        sys.path.append(d)

try:
    import urllib.request
except ImportError:
    pass


def print_banner() -> None:
    print("=" * 75)
    print(">> DRONE FLEET & IoT TELEMETRY OPERATOR CLI v2.6 <<")
    print("=" * 75)


# ── Command: drone fly ────────────────────────────
def cmd_drone_fly(args: argparse.Namespace) -> None:
    print_banner()
    from physics_engine import DronePhysicsEngine, FaultType

    print(f"[*] Initializing flight simulation for drone '{args.drone_id}'...")
    print(f"[*] Cruise Speed: {args.speed} km/h | Target Altitude: {args.altitude} m")
    print("-" * 75)
    print(
        f"{'SEQ':<5} | {'MODE':<10} | {'ALT(m)':<8} | {'SPD(km/h)':<10} | {'BATT(%)':<8} | {'STATUS':<15}"
    )
    print("-" * 75)

    engine = DronePhysicsEngine(target_altitude=args.altitude, cruise_speed=args.speed)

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
    print(
        f"[*] Streaming synthetic readings for device '{args.device_id}' ({args.count} samples)..."
    )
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
        print(
            f"[+] SUCCESS: Connected to {args.host}:{args.port} (Round-trip Latency: {latency:.2f}ms)"
        )
    except Exception as e:
        print(f"[X] Connection to broker failed: {e}")
    finally:
        s.close()


# ── Command: swarm simulate ───────────────────────
def cmd_swarm_simulate(args: argparse.Namespace) -> None:
    print_banner()
    from physics_engine import DronePhysicsEngine
    from swarm_engine import SwarmCoordinationEngine

    print(f"[*] Initializing multi-agent drone swarm ({args.count} drones)...")
    swarm = SwarmCoordinationEngine(warning_distance_m=30.0, critical_distance_m=12.0)
    drones = [
        DronePhysicsEngine(
            start_lat=37.7749 + (i * 0.0003),
            start_lon=-122.4194 + (i * 0.0003),
            target_altitude=50.0 + (i * 5.0),
        )
        for i in range(args.count)
    ]
    drone_ids = [f"DRONE-{i+1:02d}" for i in range(args.count)]

    print(f"{'TICK':<5} | {'ACTIVE DRONES':<15} | {'PROXIMITY ALERTS':<20} | {'MIN DIST (m)':<12}")
    print("-" * 75)

    for tick in range(1, args.steps + 1):
        for did, d in zip(drone_ids, drones):
            state = d.step(0.5)
            swarm.update_drone(
                did,
                lat=state.latitude,
                lon=state.longitude,
                alt=state.altitude_m,
                vx=state.ground_speed_kmh / 3.6,
                vy=0.0,
                vz=state.vertical_speed_mps,
            )

        alerts = swarm.evaluate_swarm_airspace()
        min_dist = min([a.current_distance_m for a in alerts]) if alerts else 999.0
        dist_str = f"{min_dist:.1f}m" if min_dist < 900.0 else ">100m"
        alert_str = f"{len(alerts)} alert(s)" if alerts else "NOMINAL (Clear)"

        print(f"{tick:<5} | {len(drone_ids):<15} | {alert_str:<20} | {dist_str:<12}")
        time.sleep(args.delay)

    print("-" * 75)
    print("[+] Swarm mission simulation completed successfully.")


# ── Command: security audit ───────────────────────
def cmd_security_audit(args: argparse.Namespace) -> None:
    print_banner()
    from security import HMACAuthManager

    print("[*] Running Zero-Trust HMAC Cryptographic Security Audit...")
    auth = HMACAuthManager(master_secret="audit-master-2026")
    device_id = "DRONE-SEC-TEST"
    payload = b'{"drone_id": "DRONE-SEC-TEST", "action": "TAKEOFF"}'
    now = int(time.time())
    nonce = "audit-nonce-1"

    # 1. Signature generation
    sig = auth.sign_request(device_id, payload, now, nonce)
    print(f"[+] 1. Generated SHA-256 HMAC Signature: {sig[:20]}...")

    # 2. Verification
    ok, _ = auth.verify_request(device_id, payload, sig, now, nonce)
    if not ok:
        raise RuntimeError("Cryptographic verification failed")
    print("[+] 2. Cryptographic Verification: PASSED (Integrity Confirmed)")

    # 3. Anti-replay test
    ok_replay, err = auth.verify_request(device_id, payload, sig, now, nonce)
    if ok_replay:
        raise RuntimeError("Replay attack should have been blocked")
    print(f"[+] 3. Anti-Replay Nonce Duplication Test: BLOCKED ({err})")

    # 4. Tampering test
    ok_tamper, err_t = auth.verify_request(device_id, payload + b"_tampered", sig, now, "nonce-2")
    if ok_tamper:
        raise RuntimeError("Tampered payload should have been blocked")
    print(f"[+] 4. Payload Tampering Detection Test: BLOCKED ({err_t})")

    print("-" * 75)
    print("[+] ALL ZERO-TRUST SECURITY AUDITS PASSED [4/4]")


# ── Command: proto bench ──────────────────────────
def cmd_proto_bench(args: argparse.Namespace) -> None:
    print_banner()
    from telemetry_proto.telemetry_codec import TelemetryBinaryCodec

    sample = {
        "drone_id": "DRONE-BENCH-01",
        "timestamp_ms": int(time.time() * 1000),
        "latitude": 37.774929,
        "longitude": -122.419416,
        "altitude_m": 120.0,
        "vertical_speed_mps": 1.2,
        "speed_kmh": 45.0,
        "heading_deg": 180.0,
        "pitch_deg": 2.0,
        "roll_deg": -1.0,
        "yaw_rate_dps": 0.5,
        "motor_rpms": [5500.0, 5510.0, 5495.0, 5505.0],
        "battery_pct": 85.0,
        "battery_voltage_v": 15.2,
        "battery_current_a": 12.5,
        "battery_temp_c": 32.0,
        "sequence_number": 1001,
    }
    json_size = len(json.dumps(sample).encode("utf-8"))
    bin_size = len(TelemetryBinaryCodec.encode_drone(sample))
    savings_pct = ((json_size - bin_size) / json_size) * 100.0

    start = time.perf_counter()
    for _ in range(args.iterations):
        buf = TelemetryBinaryCodec.encode_drone(sample)
        TelemetryBinaryCodec.decode_drone(buf)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    rate = args.iterations / max(elapsed_ms / 1000.0, 1e-6)

    print(f"[*] Binary Codec Benchmark ({args.iterations} encode+decode roundtrips)")
    print(f"[+] JSON Payload Size   : {json_size} bytes")
    print(f"[+] Binary Payload Size : {bin_size} bytes ({savings_pct:.1f}% reduction)")
    print(f"[+] Total Time          : {elapsed_ms:.2f} ms ({rate:,.0f} roundtrips/sec)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Drone Fleet & IoT Telemetry Operator CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # drone fly
    p_fly = subparsers.add_parser("drone-fly", help="Simulate a live drone flight mission")
    p_fly.add_argument("--drone-id", default="DRONE-001", help="Drone Identifier")
    p_fly.add_argument("--altitude", type=float, default=120.0, help="Target Altitude (m)")
    p_fly.add_argument("--speed", type=float, default=45.0, help="Cruise Speed (km/h)")
    p_fly.add_argument(
        "--steps", type=int, default=15, help="Number of telemetry steps to simulate"
    )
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
    p_sensor.add_argument(
        "--inject-anomalies", action="store_true", help="Inject periodic anomalies"
    )

    # gateway health
    p_health = subparsers.add_parser("gateway-health", help="Check FastAPI Gateway health")
    p_health.add_argument("--url", default="http://localhost:8000", help="Gateway URL")

    # broker ping
    p_ping = subparsers.add_parser("broker-ping", help="Ping MQTT Broker")
    p_ping.add_argument("--host", default="localhost", help="Broker host")
    p_ping.add_argument("--port", type=int, default=1883, help="Broker port")

    # swarm simulate
    p_swarm = subparsers.add_parser("swarm-simulate", help="Simulate a multi-drone swarm mission")
    p_swarm.add_argument("--count", type=int, default=3, help="Number of swarm drones")
    p_swarm.add_argument("--steps", type=int, default=10, help="Number of simulation steps")
    p_swarm.add_argument("--delay", type=float, default=0.2, help="Delay between steps")

    # security audit
    subparsers.add_parser("security-audit", help="Run zero-trust security audit")

    # proto bench
    p_bench = subparsers.add_parser(
        "proto-bench", help="Benchmark TelemetryBinaryCodec vs JSON payload size and latency"
    )
    p_bench.add_argument("--iterations", type=int, default=1000, help="Roundtrip iterations")

    args = parser.parse_args()

    if args.command == "drone-fly":
        cmd_drone_fly(args)
    elif args.command == "sensor-stream":
        cmd_sensor_stream(args)
    elif args.command == "gateway-health":
        cmd_gateway_health(args)
    elif args.command == "broker-ping":
        cmd_broker_ping(args)
    elif args.command == "swarm-simulate":
        cmd_swarm_simulate(args)
    elif args.command == "security-audit":
        cmd_security_audit(args)
    elif args.command == "proto-bench":
        cmd_proto_bench(args)


if __name__ == "__main__":
    main()
