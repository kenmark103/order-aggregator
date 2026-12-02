# Current State (Order Aggregator)

Snapshot date: 2026-12-02  
Repo: `C:\Users\v-kenmakudha\OneDrive - Microsoft\Documents\Order Aggregator`  
Git: yes (tracked files present; working tree clean at scan time except untracked local/runtime artifacts not reported by `git status --short`)

## Scope / constraints observed
- **No refactor performed yet.** This document is a map only.
- **Secrets/runtime artifacts exist locally** (not read): `.env`, `credentials/credentials.json`, `credentials/token.json`, `data/orders.db`, `data/app.log`, `data/temp/`. `.gitignore` covers most, but the files are present on disk; packaging/cleanup must explicitly exclude them.
- **Large local/vendor dirs present**: `.python/`, `venv/`, `__pycache__/` - not tracked by git but present in workspace; must be excluded from any Agensi zip/build.
- **Brand/currency hardcoding**: legacy client branding appears in tracked files (`AGENT_SPEC.md`, `README.md`, `run.py`, `ui/index.html`, `backend/extractor.py` prompt) and a fixed currency label is hardcoded in headers/config/UI (`backend/config.py` `SHEET_HEADERS`, `README.md`, extraction prompt default).

## High-level architecture
Current app is a **single-process desktop app**:
1. `run.py` initializes DB/dirs, starts Flask API in a daemon thread, starts APScheduler if configured, then launches PyWebView window (main thread). Falls back to headless loop if pywebview missing.
2. Flask (`backend/api.py`) serves static `ui/` and JSON API consumed by vanilla JS frontend.
3. Scheduler (`backend/scheduler.py`) runs `run_sync()` on interval and immediately on start; also supports manual trigger by modifying next run time.
4. Sync pipeline is orchestrated inside `scheduler.run_sync()` / `_process_attachment()` - **business logic is not separated into a reusable pipeline module**; UI/API/scheduler are coupled through shared state and direct backend imports.

## Component map

| Area | Current location | Responsibility | Key details / config |
|---|---|---|---|
| Entry point / desktop shell | `run.py` | Startup, logging, Flask thread, scheduler, PyWebView window | Logs to `data/app.log` + stdout; window title includes legacy client branding; port from `config.FLASK_PORT`. |
| Config | `backend/config.py` | Env-backed settings, paths, scopes, sheet headers, configured check | Loads `.env` from repo root; `reload()` mutates module globals; `is_configured()` requires `GEMINI_API_KEY`, `SPREADSHEET_ID`, and `credentials/credentials.json`. |
| Gmail auth/fetch | `backend/gmail_client.py` | OAuth token load/refresh/browser flow; list/fetch messages; download attachments | Scopes: `gmail.readonly`, `spreadsheets`, `drive.file`. Token at `credentials/token.json`. First run search: `GMAIL_SEARCH_QUERY + newer_than:30d`; incremental uses Gmail History API with `last_gmail_history_id` in DB `app_settings`; history expiry falls back to `newer_than:7d`. Supports `.pdf/.docx/.doc` attachments; saves to `data/temp/{message_id}_{filename}`. |
| Extraction | `backend/extractor.py` | Extract order JSON from PDF/DOCX via Gemini | PDF: pdfplumber text; if >=150 chars uses Gemini text mode, else uploads file to Gemini (vision/file mode). DOCX parsed via python-docx; `.doc` rejected. Gemini model default `gemini-2.5-flash`, lazy configured, retries 3 with backoff. Prompt hardcodes a local-market context and a fixed currency label in its JSON schema. Normalizes numeric fields; no explicit `QuotaExceeded`/`NotConfigured` error classes; malformed JSON retry is only within Gemini call loop. |
| Dedupe / persistence | `backend/db.py` | SQLite models, session helper, settings KV, dedupe check | DB: `data/orders.db`. Tables: `processed_orders`, `sync_sessions`, `app_settings`. Dedupe key is `email_message_id` unique on `ProcessedOrder` (scheduler passes `f"{message_id}_{filename}"`). `is_already_processed()` checks exact key. Stores `raw_json`, status, row range, error. |
| Sheets output | `backend/sheets_writer.py` | Append extracted rows to Google Sheets | Uses gspread with OAuth token file. Opens by `SPREADSHEET_ID`, gets/creates `SHEET_NAME`, writes header if row 1 empty, appends one row per line item. Returns `(first_row,last_row)`. Headers hardcode a fixed currency label. |
| Scheduler / orchestration | `backend/scheduler.py` | Background sync, state, manual trigger, temp cleanup | APScheduler `BackgroundScheduler`, interval `SYNC_INTERVAL_MINUTES`, immediate first run. `run_sync()` fetches emails, dedupes, extracts, writes to Sheets, records `ProcessedOrder`/`SyncSession`, updates in-memory `_state`. On item failure marks error and continues. Temp files cleaned after sync. No `needs_review` state; LLM quota/config failures surface as generic errors. |
| API | `backend/api.py` | REST endpoints for UI | Flask + CORS on `127.0.0.1:{FLASK_PORT}`. Serves `ui/`. Endpoints: `/api/status`, `/api/orders`, `/api/stats`, `/api/sync`, `/api/auth/start`, `/api/auth/status`, `/api/sheets/test`, `/api/settings` GET/POST, `/api/order/<id>/retry`. Settings POST writes `.env` directly. |
| UI | `ui/index.html`, `ui/app.js`, `ui/styles.css` | Dashboard/settings desktop web UI | Vanilla HTML/CSS/JS; polls `/api/status,/stats,/orders` every 15s. Views: Dashboard, Orders Log, Settings. Settings can save Gemini key, spreadsheet ID, sheet name, interval; can trigger OAuth and test Sheets. No wizard, no LLM-provider/model selection beyond hardcoded Gemini key field, no quota banner/needs-review UX. |
| Packaging/install scripts | `install.bat`, `install.sh`, `build.py`, `launch.bat`, `scripts/setup_python312.ps1` | Local install/build helpers | Windows install bootstraps Python 3.12/venv, installs `requirements.txt`, creates `.env` from example, generates `launch.bat`. PyInstaller build bundles `ui` and `.env.example`; copies credentials/data dirs into dist. |
| Docs/spec | `README.md`, `AGENT_SPEC.md` | User/setup/spec docs | Both contain legacy client branding and current Gemini/env-driven behavior. `AGENT_SPEC.md` describes intended/legacy design details; some drift from code (e.g. spec says `gemini-1.5-flash`, code default is `gemini-2.5-flash`). |

## Data flow (current)
1. **Scheduler/API trigger** -> `scheduler.run_sync()`.
2. **Gmail fetch** -> `gmail_client.fetch_new_emails(TEMP_DIR)` uses History API or search query, downloads supported attachments to `data/temp/`.
3. **Dedupe** -> scheduler builds `dedup_key = "{message_id}_{filename}"`; skips if `db.is_already_processed(dedup_key)`.
4. **Extract** -> `extractor.extract_order(file_path)` (pdfplumber/DOCX parse + Gemini text/file mode) returns normalized dict with `items`.
5. **Write** -> `sheets_writer.write_order(order, email_info, filename)` ensures header/worksheet and `append_rows` one row per item.
6. **Persist** -> `ProcessedOrder` saved as `synced` or `error`; `SyncSession` updated; scheduler in-memory state updated.
7. **Cleanup** -> temp files deleted after sync cycle.

## Configuration / environment variables

| Name | Used by | Current behavior |
|---|---|---|
| `GEMINI_API_KEY` | `config.py`, `extractor.py`, `api.py` settings/UI | Required for current configured check and extraction. Stored in `.env` by Settings UI. |
| `GEMINI_MODEL` | `config.py`, `extractor.py` | Optional; default `gemini-2.5-flash`. No UI field. |
| `SPREADSHEET_ID` | `config.py`, `sheets_writer.py` | Required; accepts raw ID or full Sheets URL. |
| `SHEET_NAME` | `config.py`, `sheets_writer.py` | Optional; default `Orders`. |
| `SYNC_INTERVAL_MINUTES` | `config.py`, `scheduler.py` | Optional; default `10`; scheduler rescheduled on settings save. |
| `FLASK_PORT` | `config.py`, `run.py`, `ui/app.js` | Optional; default `7432`. UI hardcodes `http://127.0.0.1:7432/api`. |

OAuth/client files (paths, not env): `credentials/credentials.json`, `credentials/token.json`. Runtime data: `data/orders.db`, `data/app.log`, `data/temp/`.

## Gaps vs requested rebuild
- No `src/orderagg/` package, no `pipeline.run_sync()`, no CLI (`orderagg`), no `scripts/sync_once.py`, no `SKILL.md`, no `pyproject.toml`, no `tests/`, no `docs/verification/`.
- Extraction is Gemini-only; no `Extractor` protocol, no script/rule extractor, no chain fallback, no `QuotaExceeded`/`NotConfigured` handling, no `needs_review` state.
- Dedupe key is message+filename only (not the spec's hash of message_id, filename, order_no, description, quantity, unit_price).
- Config is `.env` + module globals; no `platformdirs`, no JSON settings in user config dir, no OS keyring.
- Gmail scopes include `spreadsheets` and `drive.file` in addition to readonly Gmail; rebuild requires Gmail read-only only.
- UI is dashboard/settings, not first-run wizard; no optional AI key validation flow, no provider/model dropdown, no quota banner/needs_review list.
- Packaging/install is legacy desktop-oriented; no Agensi zip layout constraints implemented.

## Files/dirs to treat carefully during refactor
- **Do not read/copy secrets**: `.env`, `credentials/credentials.json`, `credentials/token.json`.
- **Do not package runtime/vendor**: `.python/`, `venv/`, `__pycache__/`, `data/`, `build/`, `dist/` if created.
- **Tracked files needing legacy-branding/currency removal**: `AGENT_SPEC.md`, `README.md`, `run.py`, `ui/index.html`, `backend/config.py`, `backend/extractor.py`, and any new docs/tests should avoid client names. Also check `ui/styles.css`/other files for incidental strings during implementation.