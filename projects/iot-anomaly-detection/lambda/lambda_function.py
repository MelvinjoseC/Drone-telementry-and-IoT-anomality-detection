"""AWS Lambda entrypoint shim re-exporting iot_lambda handler and helpers."""

try:
    from iot_lambda import (
        THRESHOLDS,
        build_alert_message,
        detect_anomalies,
        get_dynamodb_table,
        get_sns_client,
        lambda_handler,
        send_alert,
        store_reading,
    )
except ImportError:
    from .iot_lambda import (  # type: ignore[no-redef]
        THRESHOLDS,
        build_alert_message,
        detect_anomalies,
        get_dynamodb_table,
        get_sns_client,
        lambda_handler,
        send_alert,
        store_reading,
    )

__all__ = [
    "THRESHOLDS",
    "build_alert_message",
    "detect_anomalies",
    "get_dynamodb_table",
    "get_sns_client",
    "lambda_handler",
    "send_alert",
    "store_reading",
]
