"""Shared response builders and decimal serialization helpers."""

from __future__ import annotations

from decimal import Decimal
import json
from typing import Any


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that converts DynamoDB Decimal values cleanly."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Build an API Gateway REST proxy JSON response."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
        },
        "body": json.dumps(payload, cls=DecimalEncoder),
    }


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Safely parse the JSON request body from an API Gateway event."""
    raw = event.get("body")
    if raw is None or raw == "":
        raise ValueError("Request body is required.")
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object.")
    return parsed
