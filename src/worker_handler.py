"""SQS worker Lambda handler that evaluates expense policy and updates DynamoDB."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any

from common.validation import evaluate_policy, validate_claim


def _get_table() -> Any:
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _get_sns_client() -> Any:
    import boto3

    return boto3.client("sns")


def process_claim_message(
    raw_message: dict[str, Any],
    table: Any,
    sns: Any,
    topic_arn: str,
) -> dict[str, Any]:
    """Validate, apply policy rules, store item in DynamoDB, and alert if needed."""
    claim = validate_claim(raw_message)
    status, reason = evaluate_policy(claim)
    now = datetime.now(timezone.utc).isoformat()

    item = {
        **claim,
        "status": status,
        "policy_reason": reason,
        "source": raw_message.get("source", "sqs"),
        "processed_at": now,
        "updated_at": now,
    }
    table.put_item(Item=item)

    if status == "NEEDS_REVIEW":
        sns.publish(
            TopicArn=topic_arn,
            Subject=f"Expense Review Required: {claim['claim_id']}",
            Message=(
                f"Claim ID: {claim['claim_id']}\n"
                f"Employee: {claim['employee_name']} ({claim['department']})\n"
                f"Category: {claim['category']}\n"
                f"Amount: {claim['amount']} {claim['currency']}\n"
                f"Reason: {reason}\n"
            ),
        )

    return item


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    table: Any = None,
    sns: Any = None,
) -> dict[str, Any]:
    """Process a batch of SQS messages with partial batch failure reporting."""
    dynamo_table = table or _get_table()
    sns_client = sns or _get_sns_client()
    topic_arn = os.environ["SNS_TOPIC_ARN"]

    processed = 0
    failures: list[dict[str, str]] = []

    for record in event.get("Records", []):
        msg_id = record.get("messageId", "unknown")
        try:
            body = json.loads(record["body"])
            process_claim_message(body, dynamo_table, sns_client, topic_arn)
            processed += 1
        except Exception:
            failures.append({"itemIdentifier": msg_id})

    return {
        "processed": processed,
        "batchItemFailures": failures,
    }
