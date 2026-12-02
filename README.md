# Order Aggregator

Order Aggregator turns purchase-order attachments in Gmail into one row per line item in a Google Sheet. It runs locally, deduplicates in SQLite, and can be used three ways:

- **CLI:** `orderagg sync --once` for headless/agent use.
- **Desktop app:** a local Flask + pywebview window with a first-run wizard.
- **Agent skill:** `SKILL.md` at the root of this folder for Agensi.io.

The Gmail scope is read-only. The app never sends, deletes, or modifies email. There is no backend server operated by the project; the desktop UI listens only on `127.0.0.1`.

## Requirements

- Python 3.12 (`>=3.12,<3.13`).
- A Google account with Gmail and a Google Sheet shared with that account.
- Optional: a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) if LLM fallback is wanted. Script extraction works without a key.

## Install

```bash
python3.12 -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e .
```

## CLI guide

### 1. Set up

```bash
orderagg setup
```

The setup flow:

1. Opens a browser for **Sign in with Google**. The distributed app includes the publisher's OAuth desktop client; users do not create a Google Cloud project or edit `.env`.
2. Asks for the Sheet URL or ID and worksheet name, then validates access with a test read.
3. Offers optional AI extraction. Paste an API key, choose provider/model, validate with a tiny call, or skip. The key is stored in the OS keyring; it is never written to `settings.json`.
4. Asks for the optional currency label, sync interval, and Gmail label/query.

### 2. Sync

```bash
orderagg sync --once
```

Example output:

```text
emails scanned: 4
attachments processed: 6
rows added: 14
duplicates skipped: 2
needs_review: 1
errors: 0
```

Exit code is `0` unless an actual error occurred. `needs_review` is not an error: the run continues and the attachment is listed by `orderagg review`.

### 3. Check status and review

```bash
orderagg status
orderagg review
```

`status` shows whether settings and sign-in are complete, the last run, and the `needs_review` count.

## Desktop guide

Launch:

```bash
python -m orderagg.ui.app
```

The first-run wizard mirrors the CLI setup:

1. **Sign in with Google**.
2. **Pick or paste the Google Sheet** and test access.
3. **AI extraction (optional)**. A button opens Google AI Studio. The wizard explains that free-tier usage is limited and that free-tier terms may allow Google to use submitted content to improve its products. Skipping is supported.

After setup, the dashboard shows last sync, rows added, `needs_review` items, a **Sync now** button, and a quota banner with advice to wait, change model, or add billing. Settings includes provider/model dropdowns so the LLM can be changed later.

The local UI port defaults to `7432`; override with `ORDERAGG_UI_PORT` if needed.

## Agent skill

`SKILL.md` is included at the zip root. It tells an agent when to use the tool, the requirements, setup/run commands, output columns, and privacy notes. The agent calls `orderagg sync --once`, `python -m orderagg sync --once`, or `python scripts/sync_once.py`.

## Where data is stored

Non-secret settings live in the platform-specific user config directory via `platformdirs`, in `settings.json`:

- `spreadsheet_id`
- `sheet_name`
- `llm_provider`
- `llm_model`
- `currency` (default empty)
- `sync_interval_minutes`
- `gmail_label_or_query`

Runtime data lives in the platform-specific user data directory:

- `token.json` — Google OAuth token
- `orders.db` — dedupe keys, attachment status, sync history

The LLM API key is stored in the OS keyring. `.env` is only an optional fallback for `GEMINI_API_KEY` in headless environments. `.env.example` documents this.

## Extraction behavior

1. A script extractor reads text-selectable PDFs/DOCX files with regex/rules.
2. If the script extractor fails, finds no items, or is below the confidence threshold, the configured LLM extractor is used.
3. PDFs/images are sent natively to the provider where supported. JSON is validated before use, with one retry on malformed output.
4. `QuotaExceeded` and `NotConfigured` mark the attachment `needs_review` and let the sync continue.

With no LLM provider selected, the app uses script extraction only and still runs.

## Deduplication

Each row key is a SHA-256 hash of:

`message_id`, `filename`, `order_no`, `description`, `quantity`, `unit_price`.

A second run over the same mailbox adds zero new rows.

## Security and privacy

- Gmail scope is `gmail.readonly` only. Sheets scope is limited to spreadsheets the signed-in user shares with the app.
- No Drive-wide scope is requested.
- User attachment data leaves the machine only for Google APIs and, when script extraction fails, the configured LLM provider.
- No secrets, databases, tokens, logs, or runtime data are included in the repository or Agensi zip.
- Free-tier LLM terms vary. Users should review the chosen provider's terms before enabling fallback.

## Troubleshooting

| Problem | Fix |
|---|---|
| Sign-in says OAuth client not configured | The maintainer must package a published desktop OAuth client. End users should not need to change anything. |
| Sheet test fails | Share the sheet with the signed-in Google account and confirm the ID. |
| Many `needs_review` rows | Run `orderagg review`. If the reason is quota, wait, change model, or add provider billing, then retry from the dashboard. |
| No rows written | Check the Gmail label/query in Settings and confirm attachments are `.pdf`, `.docx`, `.doc`, or images. |
| LLM model errors | Set a valid model name for the selected provider in Settings. Model names are read from settings, not hardcoded. |

## Packaging

### Agensi zip

```bash
python packaging/build_agensi_zip.py
```

Creates `dist/orderagg-agensi.zip` with `SKILL.md` at the root. It includes `src/`, `scripts/`, `requirements.txt`, `.env.example`, `pyproject.toml`, and `README.md`; it excludes UI assets, packaging, tests, `.git`, secrets, and data.

### Desktop build

```bash
python packaging/build_desktop.py
```

Creates a one-file binary in `dist/`. macOS and Linux equivalents are in `packaging/build_macos.sh` and `packaging/build_linux.sh`.

Before distributing a desktop build, the maintainer must place the published OAuth desktop client metadata in `src/orderagg/google/oauth_client.json` (or set `ORDERAGG_OAUTH_CLIENT_FILE` during build). The repository version contains a placeholder only.
