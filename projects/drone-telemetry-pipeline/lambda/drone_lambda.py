"""
lambda_function.py
────────────────────────────────────────────────────────
AWS Lambda triggered by Kinesis Data Stream.
Processes drone telemetry records, runs spatial-temporal
flight anomaly checks, and stores enriched data to S3.

Trigger : Kinesis Data Stream (DroneDataStream)
Output  : S3 bucket (partitioned JSON objects)
          Path: telemetry/YYYY/MM/DD/HH/drone_id_timestamp.json
Author  : Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import base64
import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import boto3

# Add engine path to sys.path
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.abspath(os.path.join(current_dir, ".."))
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

try:
    from engine.flight_anomaly_detector import CompositeFlightAnomalyDetector

    _flight_detector: Optional[CompositeFlightAnomalyDetector] = CompositeFlightAnomalyDetector()
except ImportError:
    _flight_detector = None

# ── Logging Configuration ─────────────────────────
logger = logging.getLogger()
log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
logger.setLevel(getattr(logging, log_level, logging.INFO))

# ── Dynamic Environment Variables ─────────────────
AWS_REGION: str = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
S3_BUCKET: str = os.environ.get("S3_BUCKET", "drone-telemetry-data")

# ── Lazy / Resilient Client Initialization ────────
_s3_client: Optional[Any] = None


def get_s3_client() -> Any:
    """Return an initialized S3 client with resilient region handling."""
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3", region_name=AWS_REGION)
    return _s3_client


# ── S3 Key Builder ────────────────────────────────
def build_s3_key(drone_id: str, timestamp_str: str) -> str:
    """
    Build a partitioned S3 key for high-performance querying and Athena integration.
    Example: telemetry/2024/01/15/10/DRONE-001_2024-01-15T10-30-00Z.json
    """
    try:
        dt = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
    except Exception:
        dt = datetime.now(timezone.utc)

    sanitized_ts = timestamp_str.replace(":", "-").replace(".", "-")
    return (
        f"telemetry/"
        f"{dt.year}/{dt.month:02d}/{dt.day:02d}/{dt.hour:02d}/"
        f"{drone_id}_{sanitized_ts}.json"
    )


# ── Process single record ─────────────────────────
def process_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Decode, validate, analyze anomalies, and enrich a single Kinesis record."""
    kinesis_data = record.get("kinesis", {})
    raw_b64 = kinesis_data.get("data", "")
    if not raw_b64:
        raise ValueError("Missing field: kinesis.data")

    raw = base64.b64decode(raw_b64).decode("utf-8")
    payload: Dict[str, Any] = json.loads(raw)

    required_fields = [
        "drone_id",
        "timestamp",
        "latitude",
        "longitude",
        "altitude_m",
        "speed_kmh",
        "battery_pct",
    ]
    for field in required_fields:
        if field not in payload:
            raise ValueError(f"Missing field: {field}")

    # Evaluate Spatial-Temporal Anomalies
    anomalies_list = []
    if _flight_detector is not None:
        try:
            detected = _flight_detector.evaluate(payload)
            for a in detected:
                anomalies_list.append(
                    {
                        "type": a.anomaly_type,
                        "severity": a.severity.value,
                        "metric": a.metric,
                        "observed_value": a.observed_value,
                        "threshold": a.threshold,
                        "message": a.message,
                        "action_required": a.action_required,
                    }
                )
        except Exception as ex:
            logger.warning(f"Error during flight anomaly detection: {ex}")

    # Add processing metadata and anomaly flags
    payload["processed_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload["source"] = "kinesis-lambda-pipeline"
    payload["environment"] = os.environ.get("ENVIRONMENT", "production")
    payload["is_anomaly"] = len(anomalies_list) > 0
    payload["anomaly_count"] = len(anomalies_list)
    payload["anomalies"] = anomalies_list

    return payload


# ── Store to S3 ───────────────────────────────────
def store_to_s3(payload: Dict[str, Any], bucket_name: Optional[str] = None) -> str:
    """Write validated telemetry record to S3 bucket as formatted JSON."""
    bucket = bucket_name or S3_BUCKET
    key = build_s3_key(str(payload["drone_id"]), str(payload["timestamp"]))
    body = json.dumps(payload, indent=2)

    client = get_s3_client()
    client.put_object(
        Bucket=bucket,
        Key=key,
        Body=body,
        ContentType="application/json",
    )
    return key


# ── Main handler ──────────────────────────────────
def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Kinesis event trigger handler.
    Batches through incoming streaming telemetry records and persists to S3.
    """
    records: List[Dict[str, Any]] = event.get("Records", [])
    logger.info(f"Processing batch of {len(records)} Kinesis records")

    success_count = 0
    error_count = 0
    anomaly_records_count = 0
    processed_keys: List[str] = []

    for record in records:
        try:
            payload = process_record(record)
            s3_key = store_to_s3(payload)
            processed_keys.append(s3_key)

            if payload.get("is_anomaly", False):
                anomaly_records_count += 1
                logger.warning(
                    f"⚠️ Drone {payload['drone_id']} Anomaly Detected: "
                    f"{[a['type'] for a in payload.get('anomalies', [])]}"
                )

            logger.info(
                f"Stored telemetry: Drone={payload['drone_id']} | "
                f"Alt={payload['altitude_m']}m | "
                f"Speed={payload['speed_kmh']}km/h | "
                f"Battery={payload['battery_pct']}% | "
                f"S3={s3_key}"
            )
            success_count += 1
        except Exception as e:
            logger.error(f"Failed to process Kinesis record: {str(e)}", exc_info=True)
            error_count += 1

    logger.info(
        f"Batch completed: {success_count} succeeded, {error_count} failed, {anomaly_records_count} anomalies"
    )

    return {
        "statusCode": 200 if error_count == 0 else 207,
        "success_count": success_count,
        "error_count": error_count,
        "anomaly_count": anomaly_records_count,
        "processed_keys": processed_keys,
    }
