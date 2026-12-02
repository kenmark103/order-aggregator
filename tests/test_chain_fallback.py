from __future__ import annotations

from orderagg.config import Settings
from orderagg.extract.base import ExtractionError, QuotaExceeded
from orderagg.extract.chain import ChainExtractor
from orderagg.models import ExtractionResult, LineItem
from orderagg.pipeline import run_sync
from orderagg.store.db import Store

from tests.helpers import FakeGmail, FakeSheets, make_attachment, make_batch


class FailingScript:
    name = "script"

    def extract(self, att):
        raise ExtractionError("script cannot parse this")


class StubLlm:
    name = "stub-llm"

    def __init__(self):
        self.calls = 0

    def extract(self, att):
        self.calls += 1
        return ExtractionResult(
            items=[LineItem(description="Fallback item", quantity=1)],
            extractor=self.name,
            confidence=0.9,
        )


class QuotaLlm:
    name = "quota-llm"

    def extract(self, att):
        raise QuotaExceeded("429 quota reached")


def test_script_failure_calls_llm():
    llm = StubLlm()
    chain = ChainExtractor(
        Settings(llm_provider="gemini", llm_model="configured-model"),
        script=FailingScript(),
        llm=llm,
    )

    result = chain.extract(make_attachment())

    assert llm.calls == 1
    assert result.items[0].description == "Fallback item"
    assert result.extractor == "stub-llm"


def test_quota_marks_review_and_run_continues(tmp_path):
    first = make_attachment("first.pdf", "msg-1")
    second = make_attachment("second.pdf", "msg-2")
    batch = make_batch(first, second)
    store = Store(tmp_path / "orders.db")
    sheets = FakeSheets()
    chain = ChainExtractor(
        Settings(llm_provider="gemini", llm_model="configured-model"),
        script=FailingScript(),
        llm=QuotaLlm(),
    )

    summary = run_sync(
        Settings(spreadsheet_id="sheet"),
        store=store,
        gmail=FakeGmail([batch]),
        sheets=sheets,
        extractor=chain,
    )

    assert summary.attachments_processed == 2
    assert summary.needs_review == 2
    assert summary.errors == 0
    assert store.needs_review_count() == 2
    assert sheets.calls == []
