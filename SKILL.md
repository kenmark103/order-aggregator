---
name: order-aggregator
description: Aggregate purchase-order attachments from Gmail into Google Sheets using local extraction, SQLite deduplication, and an optional LLM fallback.
---

# Order Aggregator

## When to use
Use this skill when a user wants to:

- collect purchase orders sent to Gmail as PDF, DOCX, or image attachments,
- extract one row per line item into an existing Google Sheet,
- avoid duplicate rows when the same email is processed again,
- run the process headlessly from an agent or from the desktop app.

## Requirements

- Python 3.12 and the pinned requirements from `requirements.txt`.
- A Google account with Gmail and a target Google Sheet. The sheet must be shared with that account.
- Completion of `orderagg setup` (or the desktop first-run wizard) before syncing.
- Optional: a user-supplied Gemini API key (or another supported LLM key) for attachments the script extractor cannot read. A key is not required for script-only extraction.

## Setup

From the unzipped folder:

```bash
python -m pip install -r requirements.txt
python -m pip install .
orderagg setup
```

If `orderagg` is not on `PATH`, use `python -m orderagg setup` instead.

`setup` opens a browser for Google sign-in, asks for the Sheet URL or ID, tests access, and optionally stores an LLM API key in the OS keyring.

Desktop users can launch the wizard instead:

```bash
python -m orderagg.ui.app
```

## Run

```bash
orderagg sync --once
```

If `orderagg` is not on `PATH`, use `python -m orderagg sync --once`.

The command prints a summary and exits `0` on success (`1` on an actual error). Attachments that hit an LLM quota or missing-key condition are marked `needs_review` and do not fail the whole run.

Inspect flagged attachments with:

```bash
orderagg review
```

Check configuration, sign-in, last run, and review count with:

```bash
orderagg status
```

## Output columns

The app ensures the header row once. Columns are:

`Synced At`, `Order Date`, `Order #`, `Customer`, `Branch`, `Item Description`, `Quantity`, `Unit`, `Unit Price`, `Line Total`, `Email Subject`, `Attachment`.

If the user configured a currency label, the price columns are written as `Unit Price (<currency>)` and `Line Total (<currency>)`.

## Notes

- Gmail access is read-only. The app never sends, deletes, labels, or modifies email.
- The setup flow uses a paste-and-test Sheet step rather than a Drive picker, so no Drive-wide scope is requested.
- Data is processed on the user's machine. It leaves the machine only for Google APIs and, when script extraction fails, the configured LLM provider.
- The user supplies their own Gemini (or other) API key if LLM fallback is wanted. The app does not claim that no API keys are needed.
- Free-tier LLM usage is limited and may be subject to provider terms about submitted content. Users should review those terms before enabling fallback.
- There is no backend server operated by this project. The desktop UI uses a local-only Flask listener bound to `127.0.0.1`.
- Re-running a sync does not create duplicate rows.
