"""Rule-based extractor for text-selectable PDFs and DOCX files."""

from __future__ import annotations

import io
import re
from typing import Any

from ..models import Attachment, ExtractionResult, LineItem
from .base import ExtractionError, Extractor

MIN_TEXT_CHARS = 120


class ScriptExtractor:
    name = "script"

    def extract(self, att: Attachment) -> ExtractionResult:
        ext = att.filename.lower().rsplit(".", 1)[-1]
        if ext == "pdf":
            text = _pdf_text(att.data)
        elif ext == "docx":
            text = _docx_text(att.data)
        elif ext in {"png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff"}:
            raise ExtractionError("Script extractor cannot read image-only attachments")
        elif ext == "doc":
            raise ExtractionError("Legacy .doc files are not supported; convert to .docx/PDF")
        else:
            raise ExtractionError(f"Unsupported attachment type: .{ext}")

        if len(text.strip()) < MIN_TEXT_CHARS:
            raise ExtractionError("Not enough selectable text for script extraction")

        items = _parse_items(text)
        if not items:
            raise ExtractionError("Script extractor found no line items")

        # A parsed item is useful even without an LLM key. Keep the base above
        # the chain threshold so script-only mode works for small POs too.
        confidence = min(0.95, 0.8 + 0.02 * min(len(items), 8))
        return ExtractionResult(items=items, extractor=self.name, confidence=confidence)


def _pdf_text(data: bytes) -> str:
    import pdfplumber

    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            if text.strip():
                pages.append(text)
    return "\n".join(pages)


def _docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text)
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


_DATE = re.compile(
    r"\b(20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]20\d{2})\b"
)
_ORDER_NO = re.compile(
    r"\b(?:PO|P\.O\.?|Order|Purchase Order)\s*(?:No\.?|#|:)?\s*([A-Z0-9][A-Z0-9\-\/]+)\b",
    re.IGNORECASE,
)
_MONEY = re.compile(r"(?P<num>\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)")


def _parse_items(text: str) -> list[LineItem]:
    order_date = _first_group(_DATE, text)
    order_no = _first_group(_ORDER_NO, text)
    customer = _label(text, ["Customer", "Bill To", "Ship To", "Vendor", "Supplier"])
    branch = _label(text, ["Branch", "Store", "Location", "Deliver To", "Ship To"])

    items: list[LineItem] = []
    for raw in text.splitlines():
        line = " ".join(raw.split()).strip(" -|\t")
        if len(line) < 4:
            continue
        if _is_noise(line):
            continue
        item = _parse_line(line, order_date, order_no, customer, branch)
        if item is not None:
            items.append(item)

    # Deduplicate obvious repeats from repeated table headers/footers.
    seen: set[tuple[Any, ...]] = set()
    unique: list[LineItem] = []
    for item in items:
        key = (
            item.order_no,
            item.description.lower(),
            item.quantity,
            item.unit_price,
            item.line_total,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _first_group(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _label(text: str, labels: list[str]) -> str | None:
    pattern = re.compile(
        r"(?im)^(?:" + "|".join(re.escape(label) for label in labels) + r")\s*[:\-]\s*(.+)$"
    )
    match = pattern.search(text)
    if not match:
        return None
    value = match.group(1).strip(" -|")
    return value or None


def _is_noise(line: str) -> bool:
    lower = line.lower()
    if lower in {"description quantity unit price total", "item description qty unit price total"}:
        return True
    noise = (
        "page ",
        "subtotal",
        "grand total",
        "total amount",
        "tax",
        "vat",
        "terms",
        "payment",
        "invoice",
    )
    if any(lower.startswith(item) for item in noise):
        return True
    if lower in {"quantity", "unit", "price", "total"}:
        return True
    return False


def _parse_line(
    line: str,
    order_date: str | None,
    order_no: str | None,
    customer: str | None,
    branch: str | None,
) -> LineItem | None:
    # Pattern: description qty unit unit_price line_total
    m = re.match(
        r"^(?P<desc>.+?)\s+"
        r"(?P<qty>\d+(?:\.\d+)?)\s*"
        r"(?P<unit>[A-Za-z]{1,10})?\s+"
        r"(?P<price>\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s+"
        r"(?P<total>\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)$",
        line,
    )
    if m:
        desc = m.group("desc").strip(" -|")
        if not _looks_like_description(desc):
            return None
        return LineItem(
            order_date=order_date,
            order_no=order_no,
            customer=customer,
            branch=branch,
            description=desc,
            quantity=_to_float(m.group("qty")),
            unit=(m.group("unit") or "").upper() or None,
            unit_price=_to_float(m.group("price")),
            line_total=_to_float(m.group("total")),
        )

    # Pattern: description qty [unit]
    m2 = re.match(
        r"^(?P<desc>[A-Za-z].{2,}?)\s+(?P<qty>\d+(?:\.\d+)?)\s*(?P<unit>[A-Za-z]{1,10})?$",
        line,
    )
    if m2 and _looks_like_description(m2.group("desc")):
        return LineItem(
            order_date=order_date,
            order_no=order_no,
            customer=customer,
            branch=branch,
            description=m2.group("desc").strip(" -|"),
            quantity=_to_float(m2.group("qty")),
            unit=(m2.group("unit") or "").upper() or None,
        )
    return None


def _looks_like_description(text: str) -> bool:
    text = text.strip()
    if len(text) < 3:
        return False
    if not re.search(r"[A-Za-z]", text):
        return False
    if re.fullmatch(r"[\d\W_]+", text):
        return False
    return True


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.replace(",", ""))
    except ValueError:
        return None
