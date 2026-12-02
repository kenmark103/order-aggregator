# OAuth Scope Justification

| Scope | Why it is needed | Where used in code | Notes |
|---|---|---|---|
| `https://www.googleapis.com/auth/gmail.readonly` | Find purchase-order emails and read supported attachments. | `src/orderagg/google/auth.py` (SCOPES); `src/orderagg/google/gmail.py` (`messages.list`, `messages.get`, `attachments.get`) | Strictly read-only. The app never sends, deletes, labels, or modifies email. |
| `https://www.googleapis.com/auth/spreadsheets` | Open the user-selected spreadsheet, ensure the header row, and append line-item rows. | `src/orderagg/google/auth.py` (SCOPES); `src/orderagg/google/sheets.py` (`open_by_key`, `worksheet`, `append_row`, `append_rows`) | Limited to spreadsheets the signed-in user can access. No Drive-wide scope is requested. |

## Explicitly not requested

- `gmail.modify`, `gmail.send`, `gmail.compose`, or any write Gmail scope.
- `drive` or `drive.file`. The app uses the Sheets API directly and does not need Drive file listing or management.
- Any Cloud/backend scope. The project operates no backend server of its own.

## Verification talking points

- The narrowest Gmail scope is used because the product only reads attachments.
- Spreadsheet access is necessary to write the aggregated output chosen by the user.
- The consent screen should display a clear "Sign in with Google" flow and explain local processing.
