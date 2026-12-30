"""S3-triggered Lambda handler that parses uploaded CSV expense batches."""

from __future__ import annotations

import csv
import io
import json
import os
from typing import Any
from urllib.parse import unquote_plus

from common.responses import DecimalEncoder
from common.validation import validate_claim


def _get_s3_client() -> Any:
    import boto3

    return boto3.client("s3")


def _get_sqs_client() -> Any:
    import boto3

    return boto3.client("sqs")


def parse_csv_claims(csv_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse CSV text into valid normalized claims and per-row validation errors."""
    valid_claims: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    reader = csv.DictReader(io.StringIO(csv_text))
    for line_no, row in enumerate(reader, start=2):
        try:
            claim = validate_claim(row)
            claim["source"] = "s3_csv"
            valid_claims.append(claim)
        except ValueError as exc:
            errors.append({"line": line_no, "error": str(exc), "row": row})

    return valid_claims, errors


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    s3: Any = None,
    sqs: Any = None,
) -> dict[str, Any]:
    """Read uploaded CSV files from S3 and enqueue valid expense claims to SQS."""
    s3_client = s3 or _get_s3_client()
    sqs_client = sqs or _get_sqs_client()
    queue_url = os.environ["QUEUE_URL"]

    queued_count = 0
    error_count = 0
    file_results: list[dict[str, Any]] = []

    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])

        obj = s3_client.get_object(Bucket=bucket, Key=key)
        content = obj["Body"].read().decode("utf-8")
        claims, errors = parse_csv_claims(content)

        for claim in claims:
            sqs_client.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps(claim, cls=DecimalEncoder),
            )
            queued_count += 1

        error_count += len(errors)
        file_results.append(
            {
                "bucket": bucket,
                "key": key,
                "queued": len(claims),
                "errors": errors,
            }
        )

    return {
        "statusCode": 200,
        "queued_count": queued_count,
        "error_count": error_count,
        "files": file_results,
    }
