# Order Aggregator — Complete Agent Build Spec
> **Purpose:** This document is a complete, self-contained specification an AI agent can follow to reproduce the entire Order Aggregator application from scratch. Every file path, dependency, design decision, and wiring detail is documented here.

---

## 1. Project Overview

A Python desktop application for **Promasidor Kenya** sales reps that:
- Polls a Gmail inbox every N minutes for emails containing PDF/DOCX purchase order attachments
- Extracts order line items using **Gemini 1.5 Flash** (handles both text-based and scanned PDFs)
- Deduplicates against a local **SQLite** database so no order is written twice
- Appends extracted items to a **Google Sheet** (one row per line item)
- Provides a **PyWebView desktop window** (HTML/CSS/JS dashboard) to monitor sync status and review orders

---

## 2. Technology Stack

| Layer | Library/Tool | Version | Purpose |
|---|---|---|---|
| Language | Python | 3.10+ | Core runtime |
| Desktop UI | pywebview | 5.1 | Chromium window around Flask UI |
| Web server | Flask + flask-cors | 3.0.3 | Local REST API for UI |
| Scheduler | APScheduler | 3.10.4 | Background polling loop |
| Database | SQLAlchemy + SQLite | 2.0.30 | Deduplication + audit log |
| Gmail | google-api-python-client | 2.127.0 | OAuth2 + email/attachment fetch |
| AI extraction | google-generativeai | 0.7.2 | Gemini 1.5 Flash |
| PDF parsing | pdfplumber | 0.11.1 | Text extraction from system-generated PDFs |
| DOCX parsing | python-docx | 1.1.2 | Word document text extraction |
| Sheets writer | gspread | 6.1.2 | Google Sheets append |
| Config | python-dotenv | 1.0.1 | `.env` file loading |
| Packaging | PyInstaller | latest | Standalone executable |

---

## 3. Complete Project Structure

```
order-aggregator/                  ← project root
├── run.py                         ← ENTRY POINT
├── requirements.txt
├── .env.example                   ← template; user copies to .env
├── .env                           ← NOT in git; user-created
├── .gitignore
├── install.bat                    ← Windows one-click installer
├── install.sh                     ← Linux/macOS installer
├── build.py                       ← PyInstaller packaging script
├── README.md                      ← user-facing setup guide
│
├── backend/
│   ├── __init__.py                ← empty package marker
│   ├── config.py                  ← all configuration constants + paths
│   ├── db.py                      ← SQLAlchemy models + session helpers
│   ├── gmail_client.py            ← OAuth2 + Gmail fetch + attachment download
│   ├── extractor.py               ← Gemini AI extraction (PDF + DOCX)
│   ├── sheets_writer.py           ← gspread Google Sheets writer
│   ├── scheduler.py               ← APScheduler polling loop + state
│   └── api.py                     ← Flask REST API (consumed by PyWebView)
│
├── ui/
│   ├── index.html                 ← dashboard HTML
│   ├── styles.css                 ← all styles (no framework)
│   └── app.js                     ← vanilla JS; polls /api/* endpoints
│
├── credentials/
│   ├── .gitkeep
│   ├── credentials.json           ← Google OAuth client secret (NOT in git)
│   └── token.json                 ← saved user token (auto-generated, NOT in git)
│
└── data/
    ├── orders.db                  ← SQLite database (auto-created)
    ├── app.log                    ← application log (auto-created)
    └── temp/                      ← downloaded attachments (auto-cleared after sync)
```

---

## 4. Environment Variables

> File: `.env` (copy from `.env.example`)

| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | ✅ YES | — | From https://aistudio.google.com → Get API Key |
| `SPREADSHEET_ID` | ✅ YES | — | Long ID string from Google Sheet URL |
| `SHEET_NAME` | No | `Orders` | Worksheet tab name |
| `SYNC_INTERVAL_MINUTES` | No | `10` | Gmail poll interval |
| `FLASK_PORT` | No | `7432` | Internal Flask port |

**How to get SPREADSHEET_ID:**
```
Sheet URL: https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMd.../edit
                                                   ^^^^^^^^^^^^^^^^^^^
                                                   This is the ID
```

---

## 5. Google Cloud Setup (One-time, per developer)

> These steps create the OAuth credentials needed to access Gmail, Sheets, Drive.

1. Go to https://console.cloud.google.com
2. Create a new project (e.g. "Order Aggregator")
3. Enable APIs:
   - `Gmail API`
   - `Google Sheets API`
   - `Google Drive API`
4. Go to **Credentials → Create Credentials → OAuth 2.0 Client ID**
5. Application type: **Desktop App**
6. Download the JSON file
7. Rename it to `credentials.json`
8. Place it at: `credentials/credentials.json`

**OAuth Scopes used:**
```python
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]
```

### Multi-user note
- `credentials.json` (client_id + client_secret) is the **same for all installations**
- Each user authenticates with **their own Google account** → gets their own `token.json`
- If your Google Cloud project is in **Testing mode**: add each user's email under  
  `OAuth consent screen → Test users` (max 100 users)
- If you want **any Google account** to authenticate: publish the app (requires Google verification)

---

## 6. File-by-File Specification

### 6.1 `run.py` — Entry point
**Responsibilities:**
- Configure logging (stdout + `data/app.log`)
- Call `init_db()` and `config.ensure_dirs()`
- Start Flask in a daemon thread on `config.FLASK_PORT`
- Start APScheduler (only if `config.is_configured()` returns True)
- Launch PyWebView window pointing to `http://127.0.0.1:{FLASK_PORT}`
- Gracefully stop scheduler on window close

**Key behaviour:**
- PyWebView `webview.start()` **must** run on the main thread
- Flask and scheduler run in daemon threads
- If pywebview is not installed, falls back to headless mode (useful during dev)

---

### 6.2 `backend/config.py` — Configuration
**Responsibilities:**
- Load `.env` with `python-dotenv`
- Define all path constants (`CREDENTIALS_DIR`, `TOKEN_FILE`, `TEMP_DIR`, etc.)
- Define `SHEET_HEADERS` list (column layout for Google Sheets)
- Expose `is_configured()` → returns True only if `GEMINI_API_KEY`, `SPREADSHEET_ID`, and `credentials.json` all exist
- Expose `ensure_dirs()` → creates `credentials/` and `data/temp/` if missing

**`SHEET_HEADERS` (12 columns, 1-based):**
```python
["Synced At", "Order Date", "Order #", "Customer", "Branch",
 "Item Description", "Quantity", "Unit", "Unit Price (KES)",
 "Line Total (KES)", "Email Subject", "Attachment"]
```

---

### 6.3 `backend/db.py` — Database
**SQLite path:** `data/orders.db`

**Tables:**

`processed_orders`:
```
id                  INTEGER PK
email_message_id    TEXT UNIQUE NOT NULL   ← dedup key (Gmail msg ID + filename)
email_subject       TEXT
email_sender        TEXT
attachment_name     TEXT
order_number        TEXT
customer_name       TEXT
branch              TEXT
order_date          TEXT
items_count         INTEGER
order_total         REAL
sheet_row_start     INTEGER
sheet_row_end       INTEGER
status              TEXT   (pending|synced|error|skipped)
error_message       TEXT
raw_json            TEXT   ← full extracted JSON for debugging
processed_at        DATETIME
synced_at           DATETIME
```

`sync_sessions`:
```
id                INTEGER PK
started_at        DATETIME
completed_at      DATETIME
emails_checked    INTEGER
new_attachments   INTEGER
orders_synced     INTEGER
errors            INTEGER
status            TEXT   (running|completed|failed)
```

`app_settings`:
```
key         TEXT PK
value       TEXT
updated_at  DATETIME
```

**Key helper functions:**
- `init_db()` — creates tables; called at startup
- `get_db()` — context manager yielding a session; auto-commits/rolls back
- `is_already_processed(email_message_id)` — deduplication check
- `get_setting(key)` / `set_setting(key, value)` — key-value config store

---

### 6.4 `backend/gmail_client.py` — Gmail
**OAuth flow:**
1. Check for `credentials/token.json`
2. If valid → use it
3. If expired + refresh token → auto-refresh silently
4. If no token → open browser via `InstalledAppFlow.run_local_server(port=0)`
5. Save new token to `credentials/token.json`

**Email fetching strategy:**
- First run: search with `has:attachment (filename:pdf OR filename:docx) newer_than:30d`
- Subsequent runs: use Gmail History API with stored `historyId` to fetch only new messages
- If historyId expires (404) → fall back to search `newer_than:7d` and reset stored ID

**Attachment filtering:**
- Supported extensions: `.pdf`, `.docx`, `.doc`
- Walk all MIME parts recursively (handles nested multipart emails)
- Save to `data/temp/{message_id}_{filename}`

**Key functions:**
- `get_credentials()` → `Credentials` object
- `fetch_new_emails(save_dir)` → list of email dicts
- `is_authenticated()` → bool (non-blocking check)
- `get_authenticated_email()` → string

**Email dict structure:**
```python
{
  "message_id": str,
  "subject": str,
  "sender": str,
  "received_at": str,
  "attachments": [
    {"filename": str, "file_path": str, "mime_type": str}
  ]
}
```

---

### 6.5 `backend/extractor.py` — AI Extraction
**Strategy (decision tree):**
```
PDF file received
    │
    ├─ pdfplumber extracts ≥ 150 chars of text?
    │       YES → send text to Gemini (text mode, faster/cheaper)
    │       NO  → upload PDF to Gemini Files API (vision mode)
    │
DOCX file → python-docx extracts paragraphs + table text → send to Gemini text mode
```

**Gemini call:**
- Model: `gemini-1.5-flash`
- `response_mime_type="application/json"` for clean structured output
- Temperature: `0.1` (deterministic extraction)
- Retry: up to 3 times with exponential backoff (2s, 4s, 8s)

**Extraction prompt asks for:**
```json
{
  "order_number": "string",
  "customer_name": "string",
  "branch": "string|null",
  "order_date": "YYYY-MM-DD",
  "delivery_date": "YYYY-MM-DD|null",
  "currency": "KES",
  "items": [
    {
      "description": "string",
      "quantity": number,
      "unit": "PCS|CTN|BALE|KG|BOX",
      "unit_price": number|null,
      "total": number|null
    }
  ],
  "order_total": number|null
}
```

**After extraction:** `_normalise()` function cleans all fields, converts numeric strings, strips currency symbols, filters empty items.

**Main entry:** `extract_order(file_path: str) → Optional[Dict]`

---

### 6.6 `backend/sheets_writer.py` — Google Sheets
**Auth:** Uses `gspread.authorize(Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES))`

**`write_order(order, email_info, attachment_name)` flow:**
1. Open spreadsheet by `SPREADSHEET_ID`
2. Get or create worksheet named `SHEET_NAME`
3. If row 1 is empty → write `SHEET_HEADERS`
4. For each item in `order["items"]` → build a 12-column row
5. `ws.append_rows(rows)` — atomic batch append
6. Return `(first_row, last_row)` for DB tracking

**Row format (12 columns):**
```
Synced At | Order Date | Order # | Customer | Branch |
Item Description | Quantity | Unit | Unit Price | Line Total |
Email Subject | Attachment Filename
```

**Additional functions:**
- `test_connection()` → `(bool, str)` — used by Settings UI
- `get_sheet_url()` → hyperlink string

---

### 6.7 `backend/scheduler.py` — Background sync loop
**Global `_state` dict** (thread-safe via `threading.Lock`):
```python
{
  "service_running": bool,
  "last_sync_at": str|None,
  "last_sync_status": str,       # "never"|"ok"|"partial"|"error"
  "last_sync_orders": int,
  "last_sync_errors": int,
  "current_sync_id": int|None,   # None = not syncing
  "recent_orders": list,         # last 20 processed orders for UI
}
```

**`run_sync()` flow:**
1. Create `SyncSession` row (status=running)
2. Call `fetch_new_emails(TEMP_DIR)`
3. For each attachment:
   - Check `is_already_processed(dedup_key)` → skip if True
   - Call `extract_order(file_path)` → get order dict
   - Call `write_order(order, ...)` → write to Sheets
   - Save `ProcessedOrder` to DB with status=synced or error
4. Update `SyncSession` (status=completed)
5. Call `_cleanup_temp_files()` → delete temp PDFs
6. Update `_state`

**Deduplication key:** `f"{email_message_id}_{attachment_filename}"`

**`start_scheduler()`:** Creates `BackgroundScheduler`, adds job with `next_run_time=datetime.now()` (runs immediately on start).

**`trigger_manual_sync()`:** Modifies existing job's `next_run_time` to `datetime.now()`.

---

### 6.8 `backend/api.py` — Flask REST API
**Base URL:** `http://127.0.0.1:7432`

| Method | Path | Description |
|---|---|---|
| GET | `/` | Serves `ui/index.html` |
| GET | `/<filename>` | Serves static files from `ui/` |
| GET | `/api/status` | Service status, auth status, last sync info |
| GET | `/api/orders` | Paginated order log (`?page=1&per_page=30`) |
| GET | `/api/stats` | Aggregate counts (total, synced, errors) |
| POST | `/api/sync` | Trigger immediate sync |
| POST | `/api/auth/start` | Launch Google OAuth browser flow |
| GET | `/api/auth/status` | Check if authenticated + email address |
| GET | `/api/sheets/test` | Test Sheets connection |
| GET | `/api/settings` | Read current settings |
| POST | `/api/settings` | Write settings to `.env` file |
| POST | `/api/order/<id>/retry` | Reset error order to pending |

**`/api/status` response:**
```json
{
  "service_running": true,
  "last_sync_at": "2026-04-20 10:35:00",
  "last_sync_status": "ok",
  "last_sync_orders": 3,
  "last_sync_errors": 0,
  "is_syncing": false,
  "authenticated": true,
  "configured": true,
  "sync_interval": 10,
  "sheet_url": "https://docs.google.com/spreadsheets/d/..."
}
```

---

### 6.9 `ui/index.html` — Dashboard
**Views (show/hide via JS):**
- `#view-dashboard` — stats cards + last 10 orders table + Sync Now button
- `#view-orders` — paginated full orders log
- `#view-settings` — Gemini key, Sheet ID, auth connect, interval

**Banners (conditionally visible):**
- `#authBanner` — shown when `is_authenticated == false`
- `#configBanner` — shown when `is_configured == false`

**No external CSS/JS frameworks.** Vanilla HTML/CSS/JS only.

---

### 6.10 `ui/styles.css`
- CSS custom properties on `:root` for all colors
- Sidebar: `#1e2235` dark background, active item `#3b4cca`
- Status dot: animated green pulse when running
- Stats grid: 4-column responsive grid
- Status badges: `synced` (green), `error` (red), `pending` (yellow), `skipped` (gray)

---

### 6.11 `ui/app.js`
**Polling:** `setInterval(refreshAll, 15000)` — refreshes status, stats, and dashboard table every 15s

**Key functions:**
- `showView(name, el)` — switches active view
- `refreshStatus()` — polls `/api/status`, updates dot/badge/banners
- `refreshStats()` — polls `/api/stats`, updates stat cards
- `refreshDashTable()` — polls `/api/orders?page=1&per_page=10`
- `loadOrders(page)` — full paginated orders log
- `triggerSync()` — POST `/api/sync`
- `startAuth()` — POST `/api/auth/start` (opens browser via Flask → Python)
- `saveSettings()` — POST `/api/settings` with form values
- `testSheets()` — GET `/api/sheets/test`

**API base:** `const API = "http://127.0.0.1:7432/api"`

---

## 7. Data Flow (End-to-End)

```
1. APScheduler fires run_sync() every 10 min
        │
2. gmail_client.fetch_new_emails()
   └─ Gmail History API (or search on first run)
   └─ Download PDF/DOCX attachments → data/temp/
        │
3. For each attachment:
   └─ db.is_already_processed(key)?  → YES: skip
                                      → NO: continue
        │
4. extractor.extract_order(file_path)
   └─ pdfplumber extracts text
   └─ len(text) >= 150?
      YES → Gemini text mode
      NO  → Gemini vision mode (upload file)
   └─ Returns normalised order dict
        │
5. sheets_writer.write_order(order, email, filename)
   └─ gspread appends rows to Google Sheet
   └─ Returns (first_row, last_row)
        │
6. db saves ProcessedOrder (status=synced, rows tracked)
        │
7. Cleanup temp files
        │
8. Update _state dict → UI polls /api/status every 15s
```

---

## 8. Installation Instructions

### Prerequisites
- Python 3.10 or newer
- Internet connection (for pip, Gmail API, Gemini API, Sheets API)
- A Google account with Gmail access

### Step 1 — Run installer
**Windows:**
```bat
install.bat
```
**Linux/macOS:**
```bash
chmod +x install.sh && ./install.sh
```

### Step 2 — Configure `.env`
Edit the `.env` file that was created:
```
GEMINI_API_KEY=AIza...          ← from aistudio.google.com
SPREADSHEET_ID=1BxiMVs0...     ← from your Google Sheet URL
```

### Step 3 — Add Google credentials
Place `credentials.json` (downloaded from Google Cloud Console) at:
```
credentials/credentials.json
```

### Step 4 — Launch
```bash
# Windows
launch.bat         (or double-click)

# Linux/Mac
./launch.sh
```

On first launch, the app opens the **browser for Google login**. Approve the requested permissions. After that, everything is automatic.

---

## 9. Packaging as Standalone Executable

```bash
pip install pyinstaller
python build.py
```

Output: `dist/OrderAggregator.zip`

**To install on another PC:**
1. Extract the ZIP
2. Put `credentials.json` in `credentials/`
3. Copy `.env.example` → `.env`, fill in values
4. Run `OrderAggregator.exe` (Windows) or `./OrderAggregator` (Linux/Mac)

> **No Python installation required** on the target machine.

---

## 10. Multi-User / Multi-PC Deployment

| Scenario | How it works |
|---|---|
| Same person, different PC | Copy `credentials.json` + run OAuth on new PC → new `token.json` |
| Different user, same org | Same `credentials.json`; each user does OAuth with their Google account |
| Google Cloud "Testing" mode | Add each user's email in Cloud Console → OAuth consent → Test Users |
| Unrestricted (any Google account) | Publish the OAuth app (requires Google verification process) |

---

## 11. Key Design Decisions

| Decision | Rationale |
|---|---|
| PyWebView over Electron | No Node.js runtime needed; Python handles everything; lighter (~50MB vs ~200MB); background service works without UI |
| Gemini 1.5 Flash over Claude/GPT | Free tier (1500 req/day); native PDF upload; no credit card; already in Google ecosystem |
| Gmail History API | Only fetches changes since last check — far fewer API calls than repeated search |
| Dedup key = `{message_id}_{filename}` | One email can have multiple attachments; tracks each independently |
| APScheduler `next_run_time=now()` | Triggers sync immediately on startup without waiting for first interval |
| SQLite over Postgres | Zero-config; single file; sufficient for this workload |
| Flask over FastAPI | Simpler; no async complexity needed for this use case |
| `data/temp/` cleanup after each sync | Prevents disk buildup; raw JSON stored in DB for reprocessing |

---

## 12. File Checklist for Agent

When reproducing this project, ensure ALL of these files exist:

```
✅ requirements.txt
✅ .env.example
✅ .gitignore
✅ run.py
✅ install.bat
✅ install.sh
✅ build.py
✅ README.md
✅ backend/__init__.py
✅ backend/config.py
✅ backend/db.py
✅ backend/gmail_client.py
✅ backend/extractor.py
✅ backend/sheets_writer.py
✅ backend/scheduler.py
✅ backend/api.py
✅ ui/index.html
✅ ui/styles.css
✅ ui/app.js
✅ credentials/.gitkeep
```

Empty dirs to create at runtime (not in git):
```
data/
data/temp/
```

Files never committed to git:
```
.env
credentials/credentials.json
credentials/token.json
data/orders.db
data/app.log
data/temp/*
```
