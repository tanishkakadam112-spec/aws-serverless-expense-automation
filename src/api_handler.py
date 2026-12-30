"""REST API Lambda handler for creating, reading, and deleting expense claims."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any

from common.responses import DecimalEncoder, json_response, parse_json_body
from common.validation import validate_claim


def _get_table() -> Any:
    import boto3

    table_name = os.environ["TABLE_NAME"]
    return boto3.resource("dynamodb").Table(table_name)


def _get_sqs_client() -> Any:
    import boto3

    return boto3.client("sqs")


def _handle_post(event: dict[str, Any], table: Any, sqs: Any) -> dict[str, Any]:
    body = parse_json_body(event)
    claim = validate_claim(body)
    now = datetime.now(timezone.utc).isoformat()

    item = {
        **claim,
        "status": "PENDING",
        "policy_reason": "Queued for automated policy evaluation.",
        "source": "api",
        "created_at": now,
        "updated_at": now,
    }
    table.put_item(Item=item)

    queue_url = os.environ["QUEUE_URL"]
    sqs.send_message(
        QueueUrl=queue_url,
        MessageBody=json.dumps(claim, cls=DecimalEncoder),
    )

    return json_response(
        202,
        {
            "message": "Expense claim accepted for processing.",
            "claim": item,
        },
    )


def _handle_get(event: dict[str, Any], table: Any) -> dict[str, Any]:
    path_params = event.get("pathParameters") or {}
    claim_id = path_params.get("claimId")

    if claim_id:
        response = table.get_item(Key={"claim_id": claim_id.upper()})
        item = response.get("Item")
        if not item:
            return json_response(404, {"error": f"Claim {claim_id} not found."})
        return json_response(200, {"claim": item})

    query_params = event.get("queryStringParameters") or {}
    status_filter = query_params.get("status")
    response = table.scan()
    items = response.get("Items", [])

    if status_filter:
        target = status_filter.strip().upper()
        items = [row for row in items if row.get("status") == target]

    items.sort(key=lambda row: row.get("updated_at", ""), reverse=True)
    return json_response(200, {"count": len(items), "claims": items})


def _handle_delete(event: dict[str, Any], table: Any) -> dict[str, Any]:
    path_params = event.get("pathParameters") or {}
    claim_id = path_params.get("claimId")
    if not claim_id:
        return json_response(400, {"error": "claimId path parameter is required."})

    normalized = claim_id.upper()
    existing = table.get_item(Key={"claim_id": normalized}).get("Item")
    if not existing:
        return json_response(404, {"error": f"Claim {normalized} not found."})

    table.delete_item(Key={"claim_id": normalized})
    return json_response(200, {"message": f"Claim {normalized} deleted."})


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    table: Any = None,
    sqs: Any = None,
) -> dict[str, Any]:
    """Dispatch API Gateway REST events by HTTP method."""
    method = (event.get("httpMethod") or "").upper()
    try:
        if method == "OPTIONS":
            return json_response(200, {"ok": True})
        if method == "POST":
            return _handle_post(event, table or _get_table(), sqs or _get_sqs_client())
        if method == "GET":
            return _handle_get(event, table or _get_table())
        if method == "DELETE":
            return _handle_delete(event, table or _get_table())
        return json_response(405, {"error": f"Method {method or 'UNKNOWN'} not allowed."})
    except ValueError as exc:
        return json_response(400, {"error": str(exc)})
    except Exception:  # pragma: no cover - safety net for unexpected AWS errors
        return json_response(500, {"error": "Internal server error."})
