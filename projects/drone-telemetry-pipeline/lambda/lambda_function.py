"""AWS Lambda entrypoint shim re-exporting drone_lambda handler and helpers."""

try:
    from drone_lambda import (
        build_s3_key,
        get_s3_client,
        lambda_handler,
        process_record,
        store_to_s3,
    )
except ImportError:
    from .drone_lambda import (  # type: ignore[no-redef]
        build_s3_key,
        get_s3_client,
        lambda_handler,
        process_record,
        store_to_s3,
    )

__all__ = [
    "build_s3_key",
    "get_s3_client",
    "lambda_handler",
    "process_record",
    "store_to_s3",
]
