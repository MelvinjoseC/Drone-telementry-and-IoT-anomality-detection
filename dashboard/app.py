"""
app.py
─────────────────────────────────────────────────────────────────────────────
Drone Fleet Mission Control & IoT Telemetry Dashboard.
Built with Streamlit, Plotly, and Folium.

Features:
- Real-time Drone Fleet Map with Waypoints, Geofence & Breadcrumbs
- 6-DoF Flight Instruments: Altitude, Speed, Attitude Tilt, Motor RPMs
- Environmental Sensor Charts with Anomaly Threshold Bands
- Live Fault Injection & Simulation Control Center
─────────────────────────────────────────────────────────────────────────────
"""

import math
import os
import random
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

GATEWAY_URL_DEFAULT = os.environ.get("GATEWAY_URL", "http://localhost:8000")

# Page configuration
st.set_page_config(
    page_title="Drone Fleet Mission Control & IoT Anomaly Hub",
    page_icon="🚁",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS for High-Tech Dark Theme ───────────
st.markdown(
    """
    <style>
    .main-title {
        font-size: 2.2rem;
        font-weight: 700;
        color: #00e5ff;
        margin-bottom: 0px;
    }
    .sub-title {
        font-size: 1.0rem;
        color: #90caf9;
        margin-bottom: 20px;
    }
    .metric-card {
        background-color: #1e293b;
        border-radius: 8px;
        padding: 15px;
        border: 1px solid #334155;
        text-align: center;
    }
    .alert-critical {
        background-color: rgba(239, 68, 68, 0.2);
        border-left: 4px solid #ef4444;
        padding: 10px;
        margin-bottom: 8px;
        border-radius: 4px;
    }
    .alert-warning {
        background-color: rgba(245, 158, 11, 0.2);
        border-left: 4px solid #f59e0b;
        padding: 10px;
        margin-bottom: 8px;
        border-radius: 4px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Session State Initialization ──────────────────
if "drone_history" not in st.session_state:
    st.session_state.drone_history = []
if "sensor_history" not in st.session_state:
    st.session_state.sensor_history = []
if "anomaly_feed" not in st.session_state:
    st.session_state.anomaly_feed = []
if "sim_tick" not in st.session_state:
    st.session_state.sim_tick = 0
if "active_fault" not in st.session_state:
    st.session_state.active_fault = "NONE"


# ── Synthetic Simulation Telemetry Generator ──────
def generate_sample_drone_data(tick: int, fault: str) -> Dict[str, Any]:
    base_lat = 37.7749
    base_lon = -122.4194

    angle = (tick * 0.1) % (2 * math.pi)
    radius = 0.003

    lat = base_lat + radius * math.cos(angle)
    lon = base_lon + radius * math.sin(angle)
    alt = 110.0 + 10.0 * math.sin(tick * 0.2)
    speed = 42.0 + random.uniform(-3, 3)
    v_speed = 0.5 * math.cos(tick * 0.2)
    pitch = -3.0 + random.uniform(-1, 1)
    roll = 4.0 * math.sin(angle)
    heading = (tick * 6) % 360

    m1 = 5500 + random.uniform(-50, 50)
    m2 = 5500 + random.uniform(-50, 50)
    m3 = 5500 + random.uniform(-50, 50)
    m4 = 5500 + random.uniform(-50, 50)

    batt_pct = max(100.0 - (tick * 0.15), 10.0)
    batt_v = 13.2 + (batt_pct / 100.0) * (16.8 - 13.2)
    batt_temp = min(28.0 + (tick * 0.05), 62.0)

    anomalies = []

    # Apply faults
    if fault == "GPS_JUMP":
        lat += 0.045
        lon += 0.045
        anomalies.append(
            {
                "type": "GEOFENCE_LATERAL_BREACH",
                "severity": "CRITICAL",
                "message": "GPS position teleportation breach detected!",
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        )
    elif fault == "ROTOR_STALL":
        m3 = 0.0
        roll = 38.0
        v_speed = -11.5
        alt = max(alt - 30.0, 5.0)
        anomalies.append(
            {
                "type": "FREEFALL_UNCONTROLLED_DESCENT",
                "severity": "CRITICAL",
                "message": "Motor 3 Stall - Uncontrolled rapid descent detected (-11.5 m/s)!",
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        )
    elif fault == "BATTERY_RUNAWAY":
        batt_pct = max(batt_pct - 35.0, 5.0)
        batt_temp = 72.0
        anomalies.append(
            {
                "type": "BATTERY_THERMAL_OVERHEAT",
                "severity": "CRITICAL",
                "message": "Battery core temperature exceeded 70°C! Thermal runaway danger.",
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        )

    return {
        "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
        "time_str": datetime.now().strftime("%H:%M:%S"),
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "altitude_m": round(alt, 1),
        "speed_kmh": round(speed, 1),
        "vertical_speed_mps": round(v_speed, 1),
        "pitch_deg": round(pitch, 1),
        "roll_deg": round(roll, 1),
        "heading_deg": round(heading, 1),
        "motor_rpms": [round(m1), round(m2), round(m3), round(m4)],
        "battery_pct": round(batt_pct, 1),
        "battery_voltage_v": round(batt_v, 2),
        "battery_temp_c": round(batt_temp, 1),
        "flight_mode": "WAYPOINT" if fault == "NONE" else "FAILSAFE",
        "anomalies": anomalies,
    }


def generate_sample_sensor_data(tick: int) -> Dict[str, Any]:
    temp = 24.0 + 4.0 * math.sin(tick * 0.1) + random.uniform(-0.5, 0.5)
    humi = 55.0 + 10.0 * math.cos(tick * 0.1) + random.uniform(-1, 1)
    press = 1013.25 + 5.0 * math.sin(tick * 0.05) + random.uniform(-0.5, 0.5)

    anomalies = []
    # Inject periodic test anomalies
    if tick % 15 == 0 and tick > 0:
        temp = 46.5
        anomalies.append(
            {
                "type": "HIGH_TEMPERATURE",
                "severity": "CRITICAL",
                "message": "Temperature exceeded critical threshold (46.5°C > 40.0°C)",
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        )
    elif tick % 22 == 0 and tick > 0:
        humi = 8.2
        anomalies.append(
            {
                "type": "LOW_HUMIDITY",
                "severity": "WARNING",
                "message": "Humidity dropped below safe threshold (8.2% < 15.0%)",
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        )

    return {
        "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
        "time_str": datetime.now().strftime("%H:%M:%S"),
        "temperature": round(temp, 2),
        "humidity": round(humi, 2),
        "pressure": round(press, 2),
        "anomalies": anomalies,
    }


def fetch_gateway_json(url: str, timeout: float = 1.5) -> Optional[Dict[str, Any]]:
    """Fetch JSON payload from FastAPI Telemetry Gateway with graceful offline fallback."""
    try:
        resp = requests.get(url, timeout=timeout)
        if resp.status_code == 200:
            data: Dict[str, Any] = resp.json()
            return data
    except Exception:
        return None
    return None


# ── Sidebar Controls ──────────────────────────────
with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/drone.png", width=80)
    st.title("Mission Control")
    st.caption("AWS IoT Core & Telemetry Pipeline")

    st.markdown("---")
    st.subheader("🔌 Telemetry Source")
    data_source = st.radio("Mode", ["Standalone Simulator", "Live API Gateway"], index=0)
    gateway_url = st.text_input("Gateway URL", value=GATEWAY_URL_DEFAULT)
    tracked_drone = st.text_input("Drone ID", value="DRONE-001")
    tracked_sensor = st.text_input("Sensor ID", value="RaspberryPi-Sensor-01")

    st.markdown("---")
    st.subheader("🛠️ Simulation Controls")

    auto_run = st.toggle("Live Telemetry Stream", value=True)
    refresh_rate = st.slider("Stream Refresh Interval (s)", 0.5, 3.0, 1.0)

    st.markdown("---")
    st.subheader("⚡ Fault Injection Engine")
    fault_choice = st.selectbox(
        "Inject Drone Fault",
        ["NONE", "GPS_JUMP", "ROTOR_STALL", "BATTERY_RUNAWAY"],
        index=0,
    )
    if st.button("Apply Fault Trigger"):
        st.session_state.active_fault = fault_choice
        if data_source == "Live API Gateway":
            try:
                requests.post(
                    f"{gateway_url.rstrip('/')}/api/v1/drones/{tracked_drone}/fault",
                    json={"fault_type": fault_choice, "duration_seconds": 15},
                    timeout=1.5,
                )
            except Exception:
                st.warning("Gateway fault dispatch failed; applied locally.")
        st.success(f"Active Fault: {fault_choice}")

    if st.button("Clear All Faults"):
        st.session_state.active_fault = "NONE"
        st.info("Flight dynamics nominal.")

    st.markdown("---")
    if st.button("Reset Telemetry Buffers"):
        st.session_state.drone_history = []
        st.session_state.sensor_history = []
        st.session_state.anomaly_feed = []
        st.session_state.sim_tick = 0
        st.rerun()

# ── Update Simulation / Live Gateway Telemetry ────
st.session_state.sim_tick += 1
gateway_swarm_status: Optional[Dict[str, Any]] = None
live_connected = False

if data_source == "Live API Gateway":
    base = gateway_url.rstrip("/")
    drone_hist_resp = fetch_gateway_json(
        f"{base}/api/v1/drones/{tracked_drone}/history?limit=60&downsample=60"
    )
    sensor_hist_resp = fetch_gateway_json(
        f"{base}/api/v1/sensors/{tracked_sensor}/history?limit=60&downsample=60"
    )
    anomalies_resp = fetch_gateway_json(f"{base}/api/v1/anomalies?limit=50")
    gateway_swarm_status = fetch_gateway_json(f"{base}/api/v1/swarm/status")

    if drone_hist_resp and drone_hist_resp.get("history"):
        live_connected = True
        hist = drone_hist_resp["history"]
        for row in hist:
            row.setdefault("time_str", str(row.get("timestamp", ""))[11:19])
            if not row.get("motor_rpms"):
                row["motor_rpms"] = [5500, 5500, 5500, 5500]
        st.session_state.drone_history = hist
        drone_sample = hist[-1]
    else:
        drone_sample = generate_sample_drone_data(
            st.session_state.sim_tick, st.session_state.active_fault
        )
        st.session_state.drone_history.append(drone_sample)

    if sensor_hist_resp and sensor_hist_resp.get("history"):
        live_connected = True
        s_hist = sensor_hist_resp["history"]
        for row in s_hist:
            row.setdefault("time_str", str(row.get("timestamp", ""))[11:19])
        st.session_state.sensor_history = s_hist
        sensor_sample = s_hist[-1]
    else:
        sensor_sample = generate_sample_sensor_data(st.session_state.sim_tick)
        st.session_state.sensor_history.append(sensor_sample)

    if anomalies_resp and anomalies_resp.get("anomalies"):
        st.session_state.anomaly_feed = [
            {
                "type": a.get("type", "ANOMALY"),
                "severity": a.get("severity", "WARNING"),
                "message": a.get("message") or a.get("description", "Anomaly detected"),
                "time": str(a.get("timestamp", ""))[11:19],
            }
            for a in reversed(anomalies_resp["anomalies"])
        ]
else:
    drone_sample = generate_sample_drone_data(
        st.session_state.sim_tick, st.session_state.active_fault
    )
    sensor_sample = generate_sample_sensor_data(st.session_state.sim_tick)
    st.session_state.drone_history.append(drone_sample)
    st.session_state.sensor_history.append(sensor_sample)
    for a in drone_sample.get("anomalies", []):
        st.session_state.anomaly_feed.insert(0, a)
    for a in sensor_sample.get("anomalies", []):
        st.session_state.anomaly_feed.insert(0, a)

if len(st.session_state.drone_history) > 60:
    st.session_state.drone_history = st.session_state.drone_history[-60:]
if len(st.session_state.sensor_history) > 60:
    st.session_state.sensor_history = st.session_state.sensor_history[-60:]
if len(st.session_state.anomaly_feed) > 50:
    st.session_state.anomaly_feed = st.session_state.anomaly_feed[:50]

# ── Dashboard Header ──────────────────────────────
st.markdown(
    '<div class="main-title">🌐 Drone Telemetry & IoT Anomaly Mission Control</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="sub-title">Production Real-Time Flight Analytics, Geofencing, & Multi-Tier Sensor Diagnostics</div>',
    unsafe_allow_html=True,
)

# ── KPI Metrics Row ───────────────────────────────
kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)

with kpi1:
    st.metric(
        "Drone Altitude",
        f"{drone_sample['altitude_m']} m",
        delta=f"{drone_sample['vertical_speed_mps']} m/s",
    )
with kpi2:
    st.metric("Ground Speed", f"{drone_sample['speed_kmh']} km/h", delta="Cruise")
with kpi3:
    batt_color = "normal" if drone_sample["battery_pct"] > 25 else "inverse"
    st.metric(
        "Battery Level",
        f"{drone_sample['battery_pct']} %",
        delta=f"{drone_sample['battery_voltage_v']} V",
    )
with kpi4:
    st.metric(
        "Sensor Temp",
        f"{sensor_sample['temperature']} °C",
        delta="Normal" if sensor_sample["temperature"] < 40 else "HIGH ALERT",
    )
with kpi5:
    st.metric(
        "Active Anomalies",
        len(st.session_state.anomaly_feed),
        delta="Alert Feed",
        delta_color="inverse",
    )

st.markdown("---")

# ── Tabs Navigation ───────────────────────────────
tab_drone, tab_3d, tab_swarm, tab_iot, tab_alerts, tab_arch = st.tabs(
    [
        "🚁 Drone Flight Tracking",
        "🌐 3D Spatial Trajectory",
        "🐝 Swarm Proximity Radar",
        "📊 IoT Environmental Sensors",
        "🚨 Live Anomaly Triage Center",
        "🏗️ Pipeline Architecture",
    ]
)

# ── TAB 1: Drone Flight Tracking ──────────────────
with tab_drone:
    d_col1, d_col2 = st.columns([3, 2])

    with d_col1:
        st.subheader("🗺️ Live Drone Flight Path & Geofence")
        df_drone = pd.DataFrame(st.session_state.drone_history)

        if not df_drone.empty:
            fig_map = px.scatter_mapbox(
                df_drone,
                lat="latitude",
                lon="longitude",
                color="altitude_m",
                size="speed_kmh",
                size_max=12,
                zoom=14,
                color_continuous_scale="Viridis",
                mapbox_style="carto-darkmatter",
                title="GPS Flight Trail & Altitude Heatmap",
            )
            fig_map.update_layout(margin={"r": 0, "t": 40, "l": 0, "b": 0}, height=420)
            st.plotly_chart(fig_map, use_container_width=True)

    with d_col2:
        st.subheader("⚙️ 6-DoF Flight Instruments & Motor RPMs")
        rpms = drone_sample["motor_rpms"]
        fig_rpm = go.Figure(
            go.Bar(
                x=["Motor 1 (CW)", "Motor 2 (CCW)", "Motor 3 (CW)", "Motor 4 (CCW)"],
                y=rpms,
                marker_color=[
                    "#00e5ff",
                    "#00e5ff",
                    "#ef4444" if rpms[2] == 0 else "#00e5ff",
                    "#00e5ff",
                ],
            )
        )
        fig_rpm.update_layout(
            title="Quadcopter 4-Rotor RPM Distribution",
            yaxis_title="RPM",
            yaxis_range=[0, 8000],
            height=200,
            margin={"r": 10, "t": 35, "l": 10, "b": 10},
        )
        st.plotly_chart(fig_rpm, use_container_width=True)

        att1, att2, att3 = st.columns(3)
        att1.metric("Pitch Angle", f"{drone_sample['pitch_deg']}°")
        att2.metric("Roll Angle", f"{drone_sample['roll_deg']}°")
        att3.metric("Heading", f"{drone_sample['heading_deg']}°")

    # Time series graphs for Drone
    st.subheader("📈 Flight Telemetry Profiles")
    t1, t2 = st.columns(2)
    with t1:
        fig_alt = px.line(
            df_drone, x="time_str", y="altitude_m", title="Altitude Profile (m)", markers=True
        )
        fig_alt.update_layout(height=260, margin={"r": 10, "t": 35, "l": 10, "b": 10})
        st.plotly_chart(fig_alt, use_container_width=True)
    with t2:
        fig_batt = px.line(
            df_drone,
            x="time_str",
            y="battery_pct",
            title="LiPo Battery Discharge Curve (%)",
            markers=True,
        )
        fig_batt.update_layout(height=260, margin={"r": 10, "t": 35, "l": 10, "b": 10})
        st.plotly_chart(fig_batt, use_container_width=True)


# ── TAB 2: 3D Spatial Trajectory ──────────────────
with tab_3d:
    st.subheader("🌐 3D Mission Flight Corridor & Spatial Path")
    df_3d = pd.DataFrame(st.session_state.drone_history)
    if not df_3d.empty and len(df_3d) > 2:
        fig_3d = go.Figure(
            data=[
                go.Scatter3d(
                    x=df_3d["longitude"],
                    y=df_3d["latitude"],
                    z=df_3d["altitude_m"],
                    mode="lines+markers",
                    marker=dict(
                        size=4,
                        color=df_3d["speed_kmh"],
                        colorscale="Viridis",
                        colorbar=dict(title="Speed (km/h)"),
                    ),
                    line=dict(color="#00e5ff", width=4),
                )
            ]
        )
        fig_3d.update_layout(
            scene=dict(
                xaxis_title="Longitude",
                yaxis_title="Latitude",
                zaxis_title="Altitude (m AGL)",
                camera=dict(eye=dict(x=1.5, y=1.5, z=1.2)),
            ),
            margin=dict(r=0, l=0, b=0, t=30),
            height=500,
            template="plotly_dark",
        )
        st.plotly_chart(fig_3d, use_container_width=True)
    else:
        st.info("Accumulating flight trajectory telemetry...")

# ── TAB 3: Swarm Proximity Radar ──────────────────
with tab_swarm:
    st.subheader("🐝 Multi-Agent Swarm Airspace Radar & De-Confliction")
    s_col1, s_col2 = st.columns([3, 2])
    tick_offset = (st.session_state.sim_tick * 5) % 360
    swarm_angles = [
        (45 + tick_offset) % 360,
        (120 + tick_offset) % 360,
        (210 - tick_offset) % 360,
        (315 + tick_offset) % 360,
    ]
    swarm_distances = [
        25.0 + 4.0 * math.sin(st.session_state.sim_tick * 0.2),
        65.0,
        15.0 + 3.0 * math.cos(st.session_state.sim_tick * 0.3),
        90.0,
    ]
    swarm_names = ["DRONE-BETA", "DRONE-GAMMA", "DRONE-DELTA", "DRONE-EPSILON"]
    with s_col1:
        fig_radar = go.Figure()
        fig_radar.add_trace(
            go.Scatterpolar(
                r=swarm_distances,
                theta=swarm_angles,
                mode="markers+text",
                text=swarm_names,
                textposition="top center",
                marker=dict(
                    size=14,
                    color=[
                        "#ef4444" if d < 18 else ("#eab308" if d < 35 else "#22c55e")
                        for d in swarm_distances
                    ],
                ),
            )
        )
        fig_radar.update_layout(
            polar=dict(
                radialaxis=dict(visible=True, range=[0, 100], title="Distance (m)"),
            ),
            showlegend=False,
            height=400,
            template="plotly_dark",
        )
        st.plotly_chart(fig_radar, use_container_width=True)
    with s_col2:
        st.markdown("### ⚠️ Airspace Collision Advisories")
        if gateway_swarm_status and live_connected:
            active_cnt = str(gateway_swarm_status.get("active_drones", 0))
            min_sep = gateway_swarm_status.get("min_separation_m")
            min_sep_str = f"{min_sep} m" if min_sep is not None else "N/A"
            for al in gateway_swarm_status.get("alerts", []):
                st.warning(
                    f"⚠️ **{al['drone_a_id']} ↔ {al['drone_b_id']}**: "
                    f"Range {al['current_distance_m']}m | TCPA {al['tcpa_seconds']}s — "
                    f"{al['deconfliction_advisory']}"
                )
            if not gateway_swarm_status.get("alerts"):
                st.info("✅ All live swarm members maintaining safe separation.")
            st.metric("Active Swarm Members", active_cnt, delta="Live Gateway")
            st.metric("Minimum Separation", min_sep_str, delta_color="inverse")
        else:
            min_sim_dist = min(swarm_distances)
            st.warning(
                f"⚠️ **DRONE-DELTA**: Range {swarm_distances[2]:.1f}m (Closing). "
                "Advisory: Climb +8m or bank right +20°."
            )
            st.metric("Active Swarm Members", "5", delta="Simulation Mode")
            st.metric("Minimum Separation", f"{min_sim_dist:.1f} m", delta_color="inverse")

# ── TAB 4: IoT Environmental Sensors ──────────────
with tab_iot:
    st.subheader("🌡️ Multi-Sensor Environmental Streams & Threshold Bands")
    df_sensor = pd.DataFrame(st.session_state.sensor_history)

    s1, s2, s3 = st.columns(3)

    with s1:
        if not df_sensor.empty:
            fig_temp = go.Figure()
            fig_temp.add_trace(
                go.Scatter(
                    x=df_sensor["time_str"],
                    y=df_sensor["temperature"],
                    mode="lines+markers",
                    name="Temp (°C)",
                    line=dict(color="#f97316"),
                )
            )
            fig_temp.add_hrect(
                y0=10,
                y1=40,
                fillcolor="rgba(34, 197, 94, 0.15)",
                line_width=0,
                annotation_text="Safe Operating Zone",
                annotation_position="top left",
            )
            fig_temp.update_layout(title="Temperature (°C)", yaxis_range=[0, 60], height=320)
            st.plotly_chart(fig_temp, use_container_width=True)

    with s2:
        if not df_sensor.empty:
            fig_hum = go.Figure()
            fig_hum.add_trace(
                go.Scatter(
                    x=df_sensor["time_str"],
                    y=df_sensor["humidity"],
                    mode="lines+markers",
                    name="Humidity (%)",
                    line=dict(color="#38bdf8"),
                )
            )
            fig_hum.add_hrect(
                y0=15,
                y1=90,
                fillcolor="rgba(34, 197, 94, 0.15)",
                line_width=0,
                annotation_text="Safe Zone",
                annotation_position="top left",
            )
            fig_hum.update_layout(title="Relative Humidity (%)", yaxis_range=[0, 100], height=320)
            st.plotly_chart(fig_hum, use_container_width=True)

    with s3:
        if not df_sensor.empty:
            fig_press = go.Figure()
            fig_press.add_trace(
                go.Scatter(
                    x=df_sensor["time_str"],
                    y=df_sensor["pressure"],
                    mode="lines+markers",
                    name="Pressure (hPa)",
                    line=dict(color="#a855f7"),
                )
            )
            fig_press.add_hrect(
                y0=950,
                y1=1080,
                fillcolor="rgba(34, 197, 94, 0.15)",
                line_width=0,
                annotation_text="Safe Zone",
                annotation_position="top left",
            )
            fig_press.update_layout(
                title="Barometric Pressure (hPa)", yaxis_range=[900, 1150], height=320
            )
            st.plotly_chart(fig_press, use_container_width=True)

# ── TAB 5: Live Anomaly Incident Feed ─────────────
with tab_alerts:
    st.subheader("🚨 Real-Time Anomaly Incident Log")
    if not st.session_state.anomaly_feed:
        st.info("✅ All systems operating within normal nominal parameters. No anomalies detected.")
    else:
        for alert in st.session_state.anomaly_feed:
            css_class = "alert-critical" if alert.get("severity") == "CRITICAL" else "alert-warning"
            st.markdown(
                f"""
                <div class="{css_class}">
                    <strong>[{alert.get('time', 'N/A')}] {alert.get('severity', 'WARNING')}: {alert.get('type', 'ANOMALY')}</strong><br/>
                    {alert.get('message', 'Parameter deviation recorded.')}
                </div>
                """,
                unsafe_allow_html=True,
            )

# ── TAB 6: Architecture Diagram ───────────────────
with tab_arch:
    st.subheader("🏗️ End-to-End AWS IoT & Streaming Data Pipelines")
    st.markdown(
        """
        ```mermaid
        graph TD
            subgraph Edge Simulators
                D[🚁 Drone 6-DoF Physics Simulator] -->|mTLS MQTT| C[🌐 AWS IoT Core]
                S[🌡️ Environmental Sensor Node] -->|mTLS MQTT| C
            end

            subgraph Drone Stream Pipeline
                C -->|Topic: drones/telemetry| R1[IoT Topic Rule]
                R1 --> KIN[🌪️ Kinesis Data Stream]
                KIN --> L1[⚡ Drone Telemetry Lambda]
                L1 -->|Partitioned JSON| S3[🪣 Amazon S3 Data Lake]
                L1 -.->|Dead Letter Queue| DLQ1[📬 SQS DLQ]
            end

            subgraph IoT Anomaly Pipeline
                C -->|Topic: sensors/environment| R2[IoT Topic Rule]
                R2 --> L2[⚡ Anomaly Detection Lambda]
                L2 -->|Multi-Tier Anomaly Engine| DDB[(📦 DynamoDB Table)]
                L2 -->|Critical Alerts| SNS[📣 Amazon SNS Topic]
                SNS --> EMAIL[📧 Email / SMS Dispatch]
            end

            subgraph Microservices & Real-Time UI
                S3 & DDB --> API[🚀 FastAPI Gateway]
                API -->|WebSocket Stream| DASH[🖥️ Streamlit Mission Control]
            end
        ```
        """
    )

# ── Auto Rerun Loop ───────────────────────────────
if auto_run:
    time.sleep(refresh_rate)
    st.rerun()
