"""
lambda_function.py
────────────────────────────────────────────────────────
AWS Lambda triggered by AWS IoT Core Rule.
Checks sensor readings for anomalies and fires SNS alerts.

Trigger : AWS IoT Rule (Topic: sensors/environment)
Output  : DynamoDB (all readings) + SNS (anomalies only)
Author  : Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3

# Add engine path to sys.path if needed
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.abspath(os.path.join(current_dir, ".."))
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

try:
    from engine.anomaly_detector import CompositeAnomalyDetector

    _composite_detector: Optional[CompositeAnomalyDetector] = CompositeAnomalyDetector()
except ImportError:
    _composite_detector = None

# ── Logging ───────────────────────────────────────
logger = logging.getLogger()
log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
logger.setLevel(getattr(logging, log_level, logging.INFO))

# ── Environment Configurations ────────────────────
AWS_REGION: str = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
DYNAMODB_TABLE_NAME: str = os.environ.get("DYNAMODB_TABLE", "SensorReadings")
SNS_TOPIC_ARN: str = os.environ.get("SNS_TOPIC_ARN", "")

# ── Lazy / Resilient Client Initialization ────────
_dynamodb_resource: Optional[Any] = None
_sns_client: Optional[Any] = None


def get_dynamodb_table() -> Any:
    """Return an initialized DynamoDB Table resource."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
    return _dynamodb_resource.Table(DYNAMODB_TABLE_NAME)


def get_sns_client() -> Any:
    """Return an initialized SNS client."""
    global _sns_client
    if _sns_client is None:
        _sns_client = boto3.client("sns", region_name=AWS_REGION)
    return _sns_client


# ── Fallback Static Anomaly Thresholds ────────────
THRESHOLDS: Dict[str, Dict[str, Any]] = {
    "temperature": {"min": 10.0, "max": 40.0, "unit": "°C"},
    "humidity": {"min": 15.0, "max": 90.0, "unit": "%"},
    "pressure": {"min": 950.0, "max": 1080.0, "unit": "hPa"},
}


# ── Anomaly Detection ─────────────────────────────
def detect_anomalies(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Check each sensor value using the multi-tier anomaly engine with static fallback.
    Returns list of anomaly dictionaries (empty if all readings are normal).
    """
    if _composite_detector is not None:
        try:
            results = _composite_detector.analyze(data)
            return [
                {
                    "sensor": r.sensor,
                    "value": r.value,
                    "unit": r.unit,
                    "type": r.anomaly_type,
                    "detector": r.detector,
                    "threshold": getattr(r, "threshold", r.value),
                    "direction": "deviation",
                    "severity": r.severity.value,
                    "score": r.score,
                    "description": r.description,
                    "recommendation": r.recommendation,
                }
                for r in results
            ]
        except Exception as e:
            logger.warning(f"Composite engine error, falling back to static rules: {e}")

    # Fallback static detection
    anomalies: List[Dict[str, Any]] = []
    for sensor, limits in THRESHOLDS.items():
        value = data.get(sensor)
        if value is None:
            continue

        try:
            val_float = float(value)
        except (ValueError, TypeError):
            continue

        if val_float < limits["min"]:
            anomalies.append(
                {
                    "sensor": sensor,
                    "value": val_float,
                    "unit": limits["unit"],
                    "type": f"LOW_{sensor.upper()}",
                    "threshold": limits["min"],
                    "direction": "below minimum",
                    "severity": "CRITICAL" if val_float < (limits["min"] * 0.8) else "WARNING",
                }
            )
        elif val_float > limits["max"]:
            anomalies.append(
                {
                    "sensor": sensor,
                    "value": val_float,
                    "unit": limits["unit"],
                    "type": f"HIGH_{sensor.upper()}",
                    "threshold": limits["max"],
                    "direction": "above maximum",
                    "severity": "CRITICAL" if val_float > (limits["max"] * 1.2) else "WARNING",
                }
            )

    return anomalies


# ── Build SNS Alert Message ───────────────────────
def build_alert_message(data: Dict[str, Any], anomalies: List[Dict[str, Any]]) -> str:
    """Build a clear, structured, human and machine-readable alert payload."""
    lines = [
        "🚨 ANOMALY ALERT — IoT Environmental Monitoring System",
        "=" * 50,
        f"Device ID : {data.get('device_id', 'Unknown')}",
        f"Timestamp : {data.get('timestamp', 'Unknown')}",
        "",
        "⚠️  Detected Anomaly Details:",
    ]

    for a in anomalies:
        desc = a.get("description", f"{a['type']}: {a['value']}{a['unit']}")
        lines.append(f"  • [{a.get('severity', 'WARNING')}] {desc}")

    lines += [
        "",
        "📊 Current Sensor Readings:",
        f"  Temperature : {data.get('temperature', 'N/A')}°C",
        f"  Humidity    : {data.get('humidity', 'N/A')}%",
        f"  Pressure    : {data.get('pressure', 'N/A')} hPa",
        "",
        "⚡ Recommended Action: Investigate field environmental conditions immediately.",
        "=" * 50,
    ]

    return "\n".join(lines)


# ── Send SNS Alert ────────────────────────────────
def send_alert(data: Dict[str, Any], anomalies: List[Dict[str, Any]]) -> Optional[str]:
    """Publish structured anomaly alert to configured SNS topic."""
    if not SNS_TOPIC_ARN or "YOUR_ACCOUNT_ID" in SNS_TOPIC_ARN:
        logger.warning("SNS_TOPIC_ARN is not properly configured. Skipping SNS notification.")
        return None

    message = build_alert_message(data, anomalies)
    subject = f"🚨 IoT Alert: {', '.join(a['type'] for a in anomalies)}"

    client = get_sns_client()
    response = client.publish(
        TopicArn=SNS_TOPIC_ARN,
        Message=message,
        Subject=subject[:100],  # SNS subject max length constraint
    )
    message_id = str(response.get("MessageId", "N/A"))
    logger.info(f"SNS alert successfully dispatched: MessageId={message_id}")
    return message_id


# ── Store to DynamoDB ─────────────────────────────
def store_reading(
    data: Dict[str, Any],
    anomalies: List[Dict[str, Any]],
    alert_sent: bool,
) -> None:
    """Store sensor reading with anomaly metadata into DynamoDB with Decimal conversion."""
    item = {
        "device_id": str(data["device_id"]),
        "timestamp": str(data["timestamp"]),
        "temperature": Decimal(str(data.get("temperature", 0))),
        "humidity": Decimal(str(data.get("humidity", 0))),
        "pressure": Decimal(str(data.get("pressure", 0))),
        "is_anomaly": len(anomalies) > 0,
        "anomaly_count": len(anomalies),
        "anomaly_types": [a["type"] for a in anomalies],
        "alert_sent": alert_sent,
        "stored_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    table = get_dynamodb_table()
    table.put_item(Item=item)


# ── Main Handler ──────────────────────────────────
def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    AWS IoT Core Rule trigger handler.
    1. Validates payload fields
    2. Runs multi-tier anomaly detection
    3. Dispatches SNS alerts for detected anomalies
    4. Persists complete reading and anomaly telemetry to DynamoDB
    """
    logger.info(f"Received IoT event: {json.dumps(event)}")

    try:
        # Validate required schema fields
        required_fields = ["device_id", "timestamp", "temperature", "humidity"]
        for f in required_fields:
            if f not in event:
                raise ValueError(f"Missing field: {f}")

        anomalies = detect_anomalies(event)
        alert_sent = False

        if anomalies:
            logger.warning(
                f"🚨 Anomaly detected on device {event['device_id']}: "
                f"{[a['type'] for a in anomalies]}"
            )
            msg_id = send_alert(event, anomalies)
            alert_sent = msg_id is not None
        else:
            logger.info(f"✅ Normal telemetry received from {event['device_id']}")

        store_reading(event, anomalies, alert_sent)

        return {
            "statusCode": 200,
            "device_id": event["device_id"],
            "is_anomaly": len(anomalies) > 0,
            "anomaly_count": len(anomalies),
            "alert_sent": alert_sent,
        }

    except ValueError as ve:
        logger.error(f"Validation error in IoT event: {ve}")
        return {"statusCode": 400, "error": str(ve)}

    except Exception as e:
        logger.error(f"Unhandled exception processing IoT reading: {e}", exc_info=True)
        return {"statusCode": 500, "error": "Internal processing error"}
