"""Optional OpenAI-compatible extractor with the same interface as Gemini."""

from __future__ import annotations

import base64
import json
import os
from typing import Any

import requests

from ..config import Settings, get_llm_api_key
from ..models import Attachment, ExtractionResult
from .base import (
    ExtractionError,
    NotConfigured,
    QuotaExceeded,
    validate_line_item_payload,
)

API_URL = "https://api.openai.com/v1/responses"
PROMPT = """Extract purchase-order line items from the attached document.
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


class OpenAIExtractor:
    name = "openai"

    def __init__(self, settings: Settings, api_key: str | None = None):
        self.settings = settings
        self.api_key = (
            api_key
            or os.getenv("OPENAI_API_KEY", "").strip()
            or get_llm_api_key(settings)
        )

    def extract(self, att: Attachment) -> ExtractionResult:
        content: list[dict[str, Any]] = [{"type": "input_text", "text": PROMPT}]
        if _native_file(att):
            encoded = base64.b64encode(att.data).decode("ascii")
            content.append(
                {
                    "type": "input_file",
                    "filename": att.filename,
                    "file_data": f"data:{att.mime_type};base64,{encoded}",
                }
            )
        else:
            content.append(
                {
                    "type": "input_text",
                    "text": f"DOCUMENT TEXT:\n{att.data.decode('utf-8', errors='replace')}",
                }
            )

        return self._request(
            {"model": self.settings.llm_model, "input": [{"role": "user", "content": content}]}
        )

    def _request(self, payload: dict[str, Any]) -> ExtractionResult:
        if not self.api_key:
            raise NotConfigured("OpenAI API key is not set")
        if not self.settings.llm_model:
            raise NotConfigured("llm_model must be set for OpenAI extraction")

        for attempt in range(2):
            try:
                response = requests.post(
                    API_URL,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=120,
                )
            except requests.RequestException as exc:
                raise ExtractionError(f"OpenAI request failed: {exc}") from exc

            if response.status_code == 429:
                raise QuotaExceeded("OpenAI quota or rate limit reached")
            if response.status_code >= 400:
                raise ExtractionError(
                    f"OpenAI request failed ({response.status_code}): {response.text[:300]}"
                )

            try:
                body = response.json()
            except ValueError as exc:
                raise ExtractionError("OpenAI returned invalid JSON") from exc

            try:
                text = _response_text(body)
                parsed = _parse_json(text)
                return validate_line_item_payload(
                    parsed, extractor=self.name, confidence=0.9
                )
            except (ExtractionError, ValueError):
                if attempt == 0:
                    continue
                raise ExtractionError("OpenAI returned invalid JSON after one retry")
        raise ExtractionError("OpenAI extraction failed")


def validate_connection(settings: Settings, api_key: str) -> None:
    if not api_key:
        raise NotConfigured("OpenAI API key is not set")
    if not settings.llm_model:
        raise NotConfigured("llm_model must be set for OpenAI")
    response = requests.post(
        API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": settings.llm_model,
            "input": "Return exactly this JSON: {\"ok\": true}",
            "text": {"format": {"type": "json_object"}},
        },
        timeout=60,
    )
    if response.status_code == 429:
        raise QuotaExceeded("OpenAI quota or rate limit reached")
    if response.status_code >= 400:
        raise ExtractionError(
            f"OpenAI connection test failed ({response.status_code}): {response.text[:300]}"
        )
    try:
        payload = _parse_json(_response_text(response.json()))
    except (ValueError, ExtractionError) as exc:
        raise ExtractionError("OpenAI connection test returned invalid JSON") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ExtractionError("OpenAI connection test returned an unexpected response")


def _native_file(att: Attachment) -> bool:
    name = att.filename.lower()
    return (
        att.mime_type.startswith("image/")
        or name.endswith(".pdf")
        or att.mime_type == "application/pdf"
    )


def _response_text(body: Any) -> str:
    text = body.get("output_text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    for item in body.get("output", []) or []:
        for content in item.get("content", []) or []:
            value = content.get("text")
            if isinstance(value, str) and value.strip():
                return value.strip()
    raise ExtractionError("OpenAI returned no text content")


def _parse_json(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return json.loads(cleaned)
