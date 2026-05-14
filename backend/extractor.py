"""AI-powered order extraction using Gemini."""
import json
import logging
import os
import re
import time
from typing import Dict, Optional

import google.generativeai as genai
import pdfplumber

from backend import config

logger = logging.getLogger(__name__)

MIN_TEXT_LENGTH = 150
_model = None
_configured_key = None
_configured_model = None

EXTRACTION_PROMPT = """
You are an expert at reading purchase orders from Kenyan supermarkets and retailers.
Extract ALL order information from this document and return ONLY a valid JSON object.

Return this exact structure. Use null if a field is not found:
{
  "order_number": "string",
  "customer_name": "string",
  "branch": "string or null",
  "order_date": "YYYY-MM-DD",
  "delivery_date": "YYYY-MM-DD or null",
  "currency": "KES",
  "items": [
    {
      "description": "string - full product name",
      "quantity": number,
      "unit": "PCS or CTN or BALE or KG or BOX",
      "unit_price": number or null,
      "total": number or null
    }
  ],
  "order_total": number or null
}

Rules:
- Include EVERY line item.
- For quantities like "2.00 CTN" set quantity=2, unit="CTN".
- Strip currency symbols from prices, return numbers only.
- Do not use thousands separators in numeric JSON values.
- If quantity has packing info like "1 CTN * 72 PCS" set quantity=1, unit="CTN".
- Return ONLY the JSON object, no markdown, no explanation, no code fences.
"""


def extract_order(file_path: str) -> Optional[Dict]:
    """Extract a normalized order dict from a PDF or DOCX file."""
    ext = os.path.splitext(file_path.lower())[1]
    try:
        if ext == ".pdf":
            return _extract_from_pdf(file_path)
        if ext == ".docx":
            return _extract_from_docx(file_path)
        if ext == ".doc":
            raise ValueError("Legacy .doc files are not supported. Save as .docx or PDF.")
        logger.warning("Unsupported file type: %s", ext)
        return None
    except Exception:
        logger.exception("Extraction failed for %s", file_path)
        raise


def _extract_from_pdf(file_path: str) -> Optional[Dict]:
    text = _extract_pdf_text(file_path)
    if len(text.strip()) >= MIN_TEXT_LENGTH:
        logger.info("Text-based PDF detected (%s chars); using text mode", len(text))
        return _call_gemini_text(text)
    logger.info("Scanned/image PDF detected; using Gemini file mode")
    return _call_gemini_file(file_path, "application/pdf")


def _extract_pdf_text(file_path: str) -> str:
    pages = []
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages.append(text)
    except Exception as exc:
        logger.warning("pdfplumber failed: %s", exc)
    return "\n".join(pages)


def _extract_from_docx(file_path: str) -> Optional[Dict]:
    from docx import Document

    doc = Document(file_path)
    text_parts = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            text_parts.append(paragraph.text)
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                text_parts.append(row_text)
    return _call_gemini_text("\n".join(text_parts))


def _get_model():
    """Configure Gemini lazily so Settings changes work without restarting."""
    global _model, _configured_key, _configured_model
    if not config.GEMINI_API_KEY:
        raise ValueError("Gemini API key is missing. Add it in Settings.")
    if (
        _model is None
        or _configured_key != config.GEMINI_API_KEY
        or _configured_model != config.GEMINI_MODEL
    ):
        genai.configure(api_key=config.GEMINI_API_KEY)
        _model = genai.GenerativeModel(config.GEMINI_MODEL)
        _configured_key = config.GEMINI_API_KEY
        _configured_model = config.GEMINI_MODEL
    return _model


def _call_gemini_text(text: str) -> Optional[Dict]:
    prompt = f"{EXTRACTION_PROMPT}\n\nDOCUMENT TEXT:\n{text}"
    return _call_gemini_with_retry([prompt])


def _call_gemini_file(file_path: str, mime_type: str) -> Optional[Dict]:
    uploaded = None
    try:
        _get_model()
        uploaded = genai.upload_file(file_path, mime_type=mime_type)
        for _ in range(30):
            uploaded = genai.get_file(uploaded.name)
            if uploaded.state.name == "ACTIVE":
                break
            if uploaded.state.name == "FAILED":
                raise ValueError("Gemini file processing failed")
            time.sleep(1)
        return _call_gemini_with_retry([EXTRACTION_PROMPT, uploaded])
    finally:
        if uploaded:
            try:
                genai.delete_file(uploaded.name)
            except Exception:
                pass


def _call_gemini_with_retry(parts: list, max_retries: int = 3) -> Optional[Dict]:
    for attempt in range(max_retries):
        raw = ""
        try:
            response = _get_model().generate_content(
                parts,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
            raw = response.text.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            return _normalise(_parse_json_response(raw))
        except json.JSONDecodeError as exc:
            logger.error("JSON parse error (attempt %s): %s\nRaw: %s", attempt + 1, exc, raw[:300])
        except Exception as exc:
            wait = 2 ** (attempt + 1)
            logger.warning("Gemini call failed (attempt %s): %s; retrying in %ss", attempt + 1, exc, wait)
            time.sleep(wait)
    raise ValueError(f"Gemini extraction failed after {max_retries} attempts using model {config.GEMINI_MODEL}")


def _parse_json_response(raw: str) -> Dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Models occasionally emit unquoted thousands separators, e.g. 1,000.
        cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", raw)
        return json.loads(cleaned)


def _normalise(data: Dict) -> Dict:
    items = data.get("items", [])
    if not isinstance(items, list):
        items = []

    cleaned_items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        description = str(item.get("description", "")).strip()
        if not description:
            continue
        cleaned_items.append({
            "description": description,
            "quantity": _safe_float(item.get("quantity")),
            "unit": str(item.get("unit", "PCS")).upper().strip() or "PCS",
            "unit_price": _safe_float(item.get("unit_price")),
            "total": _safe_float(item.get("total")),
        })

    return {
        "order_number": str(data.get("order_number") or "").strip() or None,
        "customer_name": str(data.get("customer_name") or "").strip(),
        "branch": str(data.get("branch") or "").strip() or None,
        "order_date": str(data.get("order_date") or "").strip() or None,
        "delivery_date": str(data.get("delivery_date") or "").strip() or None,
        "currency": str(data.get("currency") or "KES").strip() or "KES",
        "items": cleaned_items,
        "order_total": _safe_float(data.get("order_total")),
    }


def _safe_float(value) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").replace("KES", "").strip())
    except (TypeError, ValueError):
        return None
