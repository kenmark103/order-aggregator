from __future__ import annotations

from orderagg.config import Settings
from orderagg.models import ExtractionResult, LineItem
from orderagg.pipeline import run_sync
from orderagg.store.db import Store

from tests.helpers import (
    FakeExtractor,
    FakeGmail,
    FakeSheets,
    make_attachment,
    make_batch,
)


def test_same_attachment_rerun_adds_zero_rows(tmp_path):
    attachment = make_attachment()
    batch = make_batch(attachment)
    store = Store(tmp_path / "orders.db")
    sheets = FakeSheets()
    extractor = FakeExtractor(
        ExtractionResult(
            items=[
                LineItem(
                    order_no="PO-100",
                    description="Test item",
                    quantity=2,
                    unit="CTN",
                    unit_price=10.5,
                )
            ],
            extractor="fake",
            confidence=0.9,
        )
    )
    settings = Settings(spreadsheet_id="sheet", sheet_name="Orders")

    first = run_sync(
        settings,
        store=store,
        gmail=FakeGmail([batch]),
        sheets=sheets,
        extractor=extractor,
    )
    second = run_sync(
        settings,
        store=store,
        gmail=FakeGmail([batch]),
        sheets=sheets,
        extractor=extractor,
    )

    assert first.rows_added == 1
    assert first.errors == 0
    assert second.rows_added == 0
    assert second.duplicates_skipped == 1
    assert len(sheets.calls) == 1
