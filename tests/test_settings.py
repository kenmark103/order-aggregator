from __future__ import annotations

from orderagg.config import Settings, normalize


def test_currency_and_llm_are_empty_by_default():
    settings = Settings()

    assert settings.currency == ""
    assert settings.llm_provider == ""
    assert settings.llm_model == ""


def test_normalize_strips_values_and_extracts_sheet_id():
    settings = normalize(
        {
            "spreadsheet_id": "https://docs.google.com/spreadsheets/d/abc123/edit",
            "currency": " USD ",
            "llm_provider": " GEMINI ",
        }
    )

    assert settings.spreadsheet_id == "abc123"
    assert settings.currency == "USD"
    assert settings.llm_provider == "gemini"
