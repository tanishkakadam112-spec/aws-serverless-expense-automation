"""EventBridge-scheduled Lambda handler that sends a daily expense summary to SNS."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import os
from typing import Any


def _get_table() -> Any:
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _get_sns_client() -> Any:
    import boto3

    return boto3.client("sns")


def build_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate claim counts and totals by status."""
    counts: Counter[str] = Counter()
    totals: dict[str, Decimal] = {}

    for item in items:
        status = str(item.get("status", "UNKNOWN"))
        amount = Decimal(str(item.get("amount", "0")))
        counts[status] += 1
        totals[status] = totals.get(status, Decimal("0.00")) + amount

    grand_total = sum(totals.values(), Decimal("0.00"))
    return {
        "total_claims": len(items),
        "grand_total": str(grand_total.quantize(Decimal("0.01"))),
        "counts_by_status": dict(counts),
        "totals_by_status": {
            key: str(val.quantize(Decimal("0.01"))) for key, val in totals.items()
        },
    }


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    table: Any = None,
    sns: Any = None,
) -> dict[str, Any]:
    """Scan claims table and publish a daily status digest via SNS."""
    dynamo_table = table or _get_table()
    sns_client = sns or _get_sns_client()
    topic_arn = os.environ["SNS_TOPIC_ARN"]

    items = dynamo_table.scan().get("Items", [])
    summary = build_summary(items)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    lines = [
        f"Daily Expense Automation Digest ({today} UTC)",
        f"Total claims: {summary['total_claims']}",
        f"Total amount: {summary['grand_total']}",
        "",
        "Breakdown by status:",
    ]
    for status, count in sorted(summary["counts_by_status"].items()):
        total = summary["totals_by_status"][status]
        lines.append(f"- {status}: {count} claim(s), total {total}")

    if not summary["counts_by_status"]:
        lines.append("- No claims recorded yet.")

    sns_client.publish(
        TopicArn=topic_arn,
        Subject=f"Daily Expense Digest - {today}",
        Message="\n".join(lines),
    )

    return {"statusCode": 200, "summary": summary}
