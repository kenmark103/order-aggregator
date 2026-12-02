from __future__ import annotations

import pytest

from orderagg.config import Settings
from orderagg.extract.base import ExtractionError, validate_line_item_payload
from orderagg.models import Attachment
from orderagg.extract.llm_gemini import GeminiExtractor


def test_rejects_malformed_json_payload():
    with pytest.raises(ExtractionError):
        validate_line_item_payload(
            {"items": [{"quantity": 2}]}, extractor="test"
        )
    with pytest.raises(ExtractionError):
        validate_line_item_payload({"items": "not-a-list"}, extractor="test")
    with pytest.raises(ExtractionError):
        validate_line_item_payload(
            {"items": [{"description": "x", "quantity": "many"}]},
            extractor="test",
        )


def test_accepts_valid_json_payload():
    result = validate_line_item_payload(
        {
            "order_no": "PO-9",
            "customer": "Test Customer",
            "items": [
                {
                    "description": "Widget",
                    "quantity": "2",
                    "unit": "CTN",
                    "unit_price": 4.5,
                    "line_total": 9,
                }
            ],
        },
        extractor="test",
    )
    assert result.items[0].order_no == "PO-9"
    assert result.items[0].quantity == 2.0
    assert result.items[0].line_total == 9.0


def test_gemini_retries_once_on_malformed_output(monkeypatch):
    import orderagg.extract.llm_gemini as module

    class Response:
        def __init__(self, text):
            self.text = text

    class FakeModel:
        def __init__(self):
            self.calls = 0

        def generate_content(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return Response('{"items": [{"quantity": 2}]}')
            return Response(
                '{"items": [{"description": "Widget", "quantity": 2}]}'
            )

    class FakeTypes:
        @staticmethod
        def GenerationConfig(**kwargs):
            return kwargs

    class FakeGenai:
        types = FakeTypes()

        def __init__(self):
            self.model = FakeModel()

        def configure(self, **kwargs):
            return None

        def GenerativeModel(self, model_name):
            return self.model

    fake = FakeGenai()
    monkeypatch.setattr(module, "genai", fake)

    settings = Settings(llm_provider="gemini", llm_model="configured-model")
    att = Attachment(
        message_id="msg",
        filename="order.txt",
        mime_type="text/plain",
        data=b"Widget 2",
        email_subject="PO",
        received_at=__import__("datetime").datetime.now(),
    )

    result = GeminiExtractor(settings, api_key="test-key").extract(att)

    assert fake.model.calls == 2
    assert result.items[0].description == "Widget"
