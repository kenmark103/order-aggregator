"""Script-first extraction with optional LLM fallback."""

from __future__ import annotations

from ..config import Settings
from ..models import Attachment, ExtractionResult
from .base import ExtractionError, Extractor, NotConfigured
from .script import ScriptExtractor

DEFAULT_THRESHOLD = 0.75


class ChainExtractor:
    name = "chain"

    def __init__(
        self,
        settings: Settings,
        script: Extractor | None = None,
        llm: Extractor | None = None,
        threshold: float = DEFAULT_THRESHOLD,
    ):
        self.settings = settings
        self.script = script or ScriptExtractor()
        self.llm = llm
        self.threshold = threshold

    def extract(self, att: Attachment) -> ExtractionResult:
        script_result: ExtractionResult | None = None
        try:
            script_result = self.script.extract(att)
        except ExtractionError:
            script_result = None

        if (
            script_result is not None
            and script_result.items
            and script_result.confidence >= self.threshold
        ):
            return script_result

        if self.llm is None:
            self.llm = build_llm_extractor(self.settings)
        return self.llm.extract(att)


def build_llm_extractor(settings: Settings, api_key: str | None = None) -> Extractor:
    provider = (settings.llm_provider or "").strip().lower()
    if provider in {"", "none"}:
        raise NotConfigured(
            "No LLM provider configured. Script extraction only. "
            "Set a provider/model to enable fallback."
        )
    if provider == "gemini":
        from .llm_gemini import GeminiExtractor

        return GeminiExtractor(settings, api_key)
    if provider == "openai":
        from .llm_openai import OpenAIExtractor

        return OpenAIExtractor(settings, api_key)
    raise NotConfigured(f"Unsupported LLM provider: {provider}")


def validate_llm_connection(
    provider: str,
    model: str,
    api_key: str,
    *,
    base: Settings | None = None,
) -> None:
    """Validate provider/model/key with a tiny test call."""
    settings = Settings(
        spreadsheet_id=base.spreadsheet_id if base else "",
        sheet_name=base.sheet_name if base else "Orders",
        llm_provider=provider,
        llm_model=model,
        currency=base.currency if base else "",
    )
    if provider == "gemini":
        from .llm_gemini import validate_connection

        validate_connection(settings, api_key)
    elif provider == "openai":
        from .llm_openai import validate_connection

        validate_connection(settings, api_key)
    else:
        raise NotConfigured(f"Unsupported LLM provider: {provider}")
