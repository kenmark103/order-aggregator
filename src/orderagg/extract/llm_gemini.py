"""Gemini extractor. Sends PDFs/images natively and requests typed JSON."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import google.generativeai as genai

from ..config import Settings, get_llm_api_key
from ..models import Attachment, ExtractionResult
from .base import (
    ExtractionError,
    NotConfigured,
    QuotaExceeded,
    validate_line_item_payload,
)

PROMPT = """Extract purchase-order line items from the document.
Return ONLY a JSON object with this shape:
{
  "order_date": "YYYY-MM-DD or null",
  "order_no": "string or null",
  "customer": "string or null",
  "branch": "string or null",
  "items": [
    {
      "description": "string",
      "quantity": number or null,
      "unit": "string or null",
      "unit_price": number or null,
      "line_total": number or null
    }
  ]
}
Include every line item. Use null when a value is not present.
Do not include markdown, explanations, or code fences."""


class GeminiExtractor:
    name = "gemini"

    def __init__(self, settings: Settings, api_key: str | None = None):
        self.settings = settings
        self.api_key = (api_key or get_llm_api_key(settings)).strip()

    def _model(self) -> Any:
        if not self.api_key:
            raise NotConfigured("Gemini API key is not set")
        if not self.settings.llm_model:
            raise NotConfigured("llm_model must be set for Gemini extraction")
        genai.configure(api_key=self.api_key)
        return genai.GenerativeModel(self.settings.llm_model)

    def extract(self, att: Attachment) -> ExtractionResult:
        uploaded: Any | None = None
        temp_path: Path | None = None
        try:
            model = self._model()
            parts: list[Any] = [PROMPT]
            if _native_file(att):
                temp_path = _write_temp_file(att)
                uploaded = genai.upload_file(str(temp_path), mime_type=att.mime_type)
                uploaded = _wait_until_active(uploaded)
                parts.append(uploaded)
            else:
                parts.append(f"DOCUMENT TEXT:\n{_decode_text(att)}")
            return self._generate(model, parts)
        except (NotConfigured, QuotaExceeded, ExtractionError):
            raise
        except Exception as exc:
            if _is_quota(exc):
                raise QuotaExceeded("Gemini quota or rate limit reached") from exc
            raise ExtractionError(f"Gemini extraction failed: {exc}") from exc
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if uploaded is not None:
                try:
                    genai.delete_file(uploaded.name)
                except Exception:
                    pass

    def _generate(self, model: Any, parts: list[Any]) -> ExtractionResult:
        config = genai.types.GenerationConfig(
            temperature=0.1, response_mime_type="application/json"
        )
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                response = model.generate_content(parts, generation_config=config)
                payload = _parse_json(_response_text(response))
                return validate_line_item_payload(
                    payload, extractor=self.name, confidence=0.9
                )
            except QuotaExceeded:
                raise
            except (json.JSONDecodeError, ExtractionError) as exc:
                last_error = exc
            except Exception as exc:
                if _is_quota(exc):
                    raise QuotaExceeded("Gemini quota or rate limit reached") from exc
                raise ExtractionError(f"Gemini request failed: {exc}") from exc
        raise ExtractionError(
            f"Gemini returned invalid JSON after one retry: {last_error}"
        )


def validate_connection(settings: Settings, api_key: str) -> None:
    """Tiny test call used by the wizard/settings screen."""
    if not api_key:
        raise NotConfigured("Gemini API key is not set")
    if not settings.llm_model:
        raise NotConfigured("llm_model must be set for Gemini")
    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(settings.llm_model)
        response = model.generate_content(
            "Return exactly this JSON: {\"ok\": true}",
            generation_config=genai.types.GenerationConfig(
                response_mime_type="application/json"
            ),
        )
        payload = _parse_json(_response_text(response))
    except (NotConfigured, ExtractionError):
        raise
    except Exception as exc:
        if _is_quota(exc):
            raise QuotaExceeded("Gemini quota or rate limit reached") from exc
        raise ExtractionError(f"Gemini connection test failed: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ExtractionError("Gemini connection test returned an unexpected response")


def _native_file(att: Attachment) -> bool:
    name = att.filename.lower()
    return (
        att.mime_type.startswith("image/")
        or name.endswith(".pdf")
        or att.mime_type == "application/pdf"
    )


def _write_temp_file(att: Attachment) -> Path:
    """Write native PDF/image bytes to a short-lived local file for upload."""
    suffix = Path(att.filename).suffix or ".bin"
    descriptor, name = tempfile.mkstemp(prefix="orderagg-", suffix=suffix)
    path = Path(name)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(att.data)
    return path


def _decode_text(att: Attachment) -> str:
    try:
        return att.data.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _response_text(response: Any) -> str:
    text = getattr(response, "text", "")
    if isinstance(text, str) and text.strip():
        return text.strip()
    raise ExtractionError("Gemini returned no text content")


def _parse_json(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return json.loads(cleaned)


def _wait_until_active(uploaded: Any, timeout: int = 60) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = getattr(getattr(uploaded, "state", None), "name", "ACTIVE")
        if state == "ACTIVE":
            return uploaded
        if state == "FAILED":
            raise ExtractionError("Gemini file processing failed")
        time.sleep(1)
        uploaded = genai.get_file(uploaded.name)
    raise ExtractionError("Timed out waiting for Gemini file processing")


def _is_quota(exc: Exception) -> bool:
    if getattr(exc, "code", None) == 429:
        return True
    if type(exc).__name__ in {"ResourceExhausted", "TooManyRequests", "RateLimitError"}:
        return True
    return "429" in str(exc) or "quota" in str(exc).lower()
