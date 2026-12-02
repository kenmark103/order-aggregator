from __future__ import annotations

from orderagg.config import Settings
from orderagg.google.sheets import SheetsWriter, sheet_headers
from orderagg.models import LineItem

from tests.helpers import make_attachment, make_batch


class FakeWorksheet:
    def __init__(self):
        self.rows = []
        self.header_writes = 0

    def row_values(self, row_number):
        if self.rows and row_number == 1:
            return self.rows[0]
        return []

    def append_row(self, values, value_input_option=None):
        self.rows.append(list(values))
        self.header_writes += 1

    def append_rows(self, rows, value_input_option=None):
        self.rows.extend([list(row) for row in rows])

    def get_all_values(self):
        return list(self.rows)


class FakeSpreadsheet:
    title = "Test Sheet"

    def __init__(self, worksheet):
        self._worksheet = worksheet

    def worksheet(self, name):
        return self._worksheet

    def add_worksheet(self, **kwargs):
        return self._worksheet


class FakeClient:
    def __init__(self, worksheet):
        self._spreadsheet = FakeSpreadsheet(worksheet)

    def open_by_key(self, key):
        return self._spreadsheet


def test_header_is_written_once(monkeypatch):
    import orderagg.google.sheets as module

    worksheet = FakeWorksheet()
    monkeypatch.setattr(module.gspread, "authorize", lambda creds: FakeClient(worksheet))

    settings = Settings(spreadsheet_id="sheet", sheet_name="Orders", currency="")
    writer = SheetsWriter(credentials=None, settings=settings)
    batch = make_batch(make_attachment())
    attachment = batch.attachments[0]

    writer.append_items(batch, attachment, [LineItem(description="One", quantity=1)])
    writer.append_items(batch, attachment, [LineItem(description="Two", quantity=2)])

    assert worksheet.header_writes == 1
    assert worksheet.rows[0] == sheet_headers(settings)
    assert len(worksheet.rows) == 3
    assert worksheet.rows[0][8] == "Unit Price"
