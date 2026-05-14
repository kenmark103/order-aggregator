# Order Aggregator - Promasidor Kenya

Order Aggregator checks Gmail for purchase order attachments, extracts line items with Gemini, deduplicates them locally, and appends the results to Google Sheets.

## Runtime

Use Python 3.12 for this project. The dependency set is pinned for the stable Python 3.12 desktop runtime.

On Windows, `install.bat` uses this order:

1. Bundled `.python\tools\python.exe`, if present.
2. `py -3.12`, if Python 3.12 is installed.
3. A portable Python 3.12 download into `.python`, using PowerShell with `-ExecutionPolicy Bypass`.

That prevents newer system Python versions, such as Python 3.14, from breaking the venv.

## Setup

1. Run the installer.

   Windows:
   ```bat
   install.bat
   ```

   macOS/Linux:
   ```bash
   chmod +x install.sh
   ./install.sh
   ```

2. Edit `.env`.

   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-2.5-flash
   SPREADSHEET_ID=your_spreadsheet_id_here
   SHEET_NAME=Orders
   SYNC_INTERVAL_MINUTES=10
   FLASK_PORT=7432
   ```

3. Add Google OAuth credentials.

   Download an OAuth Desktop App JSON file from Google Cloud Console and save it as:

   ```text
   credentials/credentials.json
   ```

4. Launch the app.

   Windows:
   ```bat
   launch.bat
   ```

   macOS/Linux:
   ```bash
   ./launch.sh
   ```

## Google APIs

Enable these APIs in Google Cloud:

- Gmail API
- Google Sheets API
- Google Drive API

OAuth scopes used by the app:

```text
https://www.googleapis.com/auth/gmail.readonly
https://www.googleapis.com/auth/spreadsheets
https://www.googleapis.com/auth/drive.file
```

## Sheet Layout

Rows are appended with these columns:

```text
Synced At, Order Date, Order #, Customer, Branch, Item Description,
Quantity, Unit, Unit Price (KES), Line Total (KES), Email Subject, Attachment
```

## Troubleshooting

- If the dashboard says setup is incomplete, check `.env` and `credentials/credentials.json`.
- If extraction logs say a Gemini model was not found, set `GEMINI_MODEL=gemini-2.5-flash` in `.env`.
- If Google login fails, delete `credentials/token.json` and reconnect.
- If the sheet test fails, share the Google Sheet with the authenticated Google account.
- Logs are written to `data/app.log`.
