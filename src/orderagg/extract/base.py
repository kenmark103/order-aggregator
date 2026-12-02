"""Extractor protocol and shared extraction errors."""

from __future__ import annotations

from typing import Any, Protocol

from ..models import Attachment, ExtractionResult, LineItem


class ExtractionError(Exception):
    """Base error for extraction failures."""


class QuotaExceeded(ExtractionError):
    """LLM quota/rate limit hit."""


class NotConfigured(ExtractionError):
    """LLM provider is selected but not configured."""


class Extractor(Protocol):
    name: str

    def extract(self, att: Attachment) -> ExtractionResult: ...


def validate_line_item_payload(
    payload: Any, *, extractor: str, confidence: float = 1.0
) -> ExtractionResult:
    """Validate LLM JSON and convert it to a typed ExtractionResult.

    Raises ExtractionError on malformed output so callers can retry once or
    mark the attachment for review instead of writing bad data.
    """
    if isinstance(payload, dict):
        raw_items = payload.get("items")
        common = {
            "order_date": payload.get("order_date"),
            "order_no": payload.get("order_no", payload.get("order_number")),
            "customer": payload.get("customer", payload.get("customer_name")),
            "branch": payload.get("branch"),
        }
    elif isinstance(payload, list):
        raw_items = payload
        common = {}
    else:
        raise ExtractionError("LLM JSON must be an object with an items array")

    if not isinstance(raw_items, list):
        raise ExtractionError("LLM JSON field 'items' must be an array")
    if not raw_items:
        raise ExtractionError("LLM JSON contained no line items")

    items: list[LineItem] = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise ExtractionError(f"LLM JSON item #{index + 1} must be an object")
        description = raw.get("description", raw.get("item_description"))
        if not isinstance(description, str) or not description.strip():
            raise ExtractionError(
                f"LLM JSON item #{index + 1} has no valid description"
            )

        values = dict(common)
        for key in ("order_date", "order_no", "customer", "branch"):
            value = raw.get(key, values.get(key))
            if value is not None and not isinstance(value, str):
                raise ExtractionError(
                    f"LLM JSON item #{index + 1} field '{key}' must be a string"
                )
            values[key] = value.strip() if isinstance(value, str) else None

        items.append(
            LineItem(
                description=description.strip(),
                quantity=_number(raw.get("quantity"), "quantity", index),
                unit=_text(raw.get("unit")),
                unit_price=_number(raw.get("unit_price"), "unit_price", index),
                line_total=_number(
                    raw.get("line_total", raw.get("total")), "line_total", index
                ),
                **values,
            )
        )

    return ExtractionResult(items=items, extractor=extractor, confidence=confidence)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ExtractionError("LLM JSON field 'unit' must be a string")
    return value.strip() or None


def _number(value: Any, field: str, index: int) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ExtractionError(
            f"LLM JSON item #{index + 1} field '{field}' must be numeric"
        )
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").strip())
        except ValueError:
            pass
    raise ExtractionError(
        f"LLM JSON item #{index + 1} field '{field}' must be numeric"
    )
