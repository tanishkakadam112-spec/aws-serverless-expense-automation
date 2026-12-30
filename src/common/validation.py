"""Validation and policy evaluation rules for expense claims."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any

ALLOWED_CATEGORIES = frozenset(
    {"Travel", "Meals", "Software", "Equipment", "Training", "Office", "Other"}
)
ALLOWED_CURRENCIES = frozenset({"USD", "INR", "EUR", "GBP"})
REVIEW_THRESHOLD = Decimal("1000.00")
CLAIM_ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,31}$")


def _clean_text(value: Any, field: str, max_len: int = 120) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} cannot be empty.")
    if len(cleaned) > max_len:
        raise ValueError(f"{field} cannot exceed {max_len} characters.")
    return cleaned


def _parse_amount(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError("amount must be a positive number.")
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("amount must be a valid decimal number.") from exc
    if amount <= Decimal("0.00"):
        raise ValueError("amount must be greater than zero.")
    if amount > Decimal("100000.00"):
        raise ValueError("amount exceeds single-claim limit of 100000.00.")
    return amount


def validate_claim(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize an incoming expense claim dictionary."""
    claim_id = _clean_text(payload.get("claim_id"), "claim_id", max_len=32).upper()
    if not CLAIM_ID_PATTERN.match(claim_id):
        raise ValueError(
            "claim_id must be 3-32 characters containing only A-Z, 0-9, '-' or '_'."
        )

    employee_name = _clean_text(payload.get("employee_name"), "employee_name", 80)
    department = _clean_text(payload.get("department"), "department", 60)
    category = _clean_text(payload.get("category"), "category", 40)
    if category not in ALLOWED_CATEGORIES:
        allowed = ", ".join(sorted(ALLOWED_CATEGORIES))
        raise ValueError(f"category must be one of: {allowed}.")

    currency = _clean_text(payload.get("currency", "USD"), "currency", 3).upper()
    if currency not in ALLOWED_CURRENCIES:
        allowed = ", ".join(sorted(ALLOWED_CURRENCIES))
        raise ValueError(f"currency must be one of: {allowed}.")

    amount = _parse_amount(payload.get("amount"))
    description = _clean_text(
        payload.get("description", "General expense claim"), "description", 240
    )

    submitted_date = str(
        payload.get("submitted_date")
        or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ).strip()
    try:
        datetime.strptime(submitted_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("submitted_date must use YYYY-MM-DD format.") from exc

    return {
        "claim_id": claim_id,
        "employee_name": employee_name,
        "department": department,
        "category": category,
        "amount": amount,
        "currency": currency,
        "submitted_date": submitted_date,
        "description": description,
    }


def evaluate_policy(claim: dict[str, Any]) -> tuple[str, str]:
    """Determine claim approval status and reason based on policy rules."""
    amount = Decimal(str(claim["amount"]))
    category = claim["category"]

    if amount >= REVIEW_THRESHOLD:
        return (
            "NEEDS_REVIEW",
            f"Amount {amount} {claim['currency']} meets or exceeds manual review threshold {REVIEW_THRESHOLD}.",
        )
    if category == "Equipment" and amount >= Decimal("500.00"):
        return (
            "NEEDS_REVIEW",
            "Equipment claims of 500.00 or more require manager approval.",
        )
    return (
        "AUTO_APPROVED",
        "Claim satisfies automated expense policy thresholds.",
    )
