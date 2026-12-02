# Privacy Policy Draft — Order Aggregator

**Status:** draft for Google verification. Replace bracketed publisher details before submission.

## What the app does

Order Aggregator helps a signed-in user collect purchase-order attachments from their Gmail inbox, extract line items, avoid duplicates, and append the results to a Google Sheet that the user chooses.

## Data collected and used

| Data | Source | Purpose | Where it goes |
|---|---|---|---|
| Email metadata and attachment bytes | User's Gmail, read-only | Find and parse purchase orders | Processed locally; appended rows go to the chosen Google Sheet |
| Extracted line items | Attachments | Create spreadsheet rows | Chosen Google Sheet |
| Dedupe keys and status | Extracted line items | Prevent duplicate rows; flag review items | Local SQLite file only |
| Google OAuth token | Google sign-in | Access the chosen APIs on the user's behalf | Local OS user data directory only |
| Optional LLM API key | User | Enable fallback extraction | OS keyring; sent only to the chosen provider when used |
| Attachment content sent to LLM | Only when script extraction fails | Extract JSON line items | Configured LLM provider only |

## Local-only processing

Attachment parsing, deduplication, and orchestration run on the user's machine. The project operates no backend server. The desktop UI binds a local Flask listener to `127.0.0.1` only.

User data leaves the machine only for:

1. Google APIs selected by the user (Gmail read access and Google Sheets access), and
2. the configured LLM provider when script extraction fails and the user has enabled fallback.

## Limited Use compliance

We request Gmail data only to provide the user-requested aggregation of purchase-order attachments into their spreadsheet. We do not:

- use Gmail data to train or improve models,
- sell, share, or transfer user data to third parties except the provider explicitly chosen by the user for extraction fallback,
- use data for advertising or unrelated product development,
- access email for any purpose other than finding supported attachments and reading their content,
- send, delete, modify, or label email.

OAuth tokens are stored locally and are used only for the requested scopes.

## Retention

- Rows remain in the user's Google Sheet until the user deletes them.
- Dedupe keys, review flags, and sync history remain in the local SQLite database until the user removes the app data.
- The OAuth token can be removed with the local sign-out action or by deleting `token.json`.
- LLM API keys are stored in the OS keyring and can be removed by the user.

## User controls

Users can:

- skip LLM setup entirely and use script extraction only,
- change or remove the LLM provider/model in Settings,
- change the Gmail label/query,
- review and retry flagged attachments,
- disconnect Google access through their Google account permissions page.

## Contact

Publisher: `[PUBLISHER NAME]`  
Contact: `[PUBLISHER EMAIL]`  
Privacy policy URL: `[PUBLISHER PRIVACY URL]`
