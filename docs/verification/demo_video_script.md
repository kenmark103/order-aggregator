# Demo Video Script — Google Verification

Length target: 2–3 minutes. Show the real desktop app and a test Google account.

## 1. Intro (0:00–0:20)

**Visual:** app window and folder listing.

**Voiceover:** "Order Aggregator helps a signed-in user turn purchase-order attachments in Gmail into one row per line item in a Google Sheet. Processing happens locally; there is no project-operated backend."

## 2. Consent screen (0:20–0:50)

**Visual:** click **Sign in with Google**, show the consent screen, approve.

**Voiceover:** "The user signs in with their own Google account. The app requests read-only Gmail access to find purchase-order attachments, and Sheets access to write to the spreadsheet the user selects. It does not request permission to send, delete, or modify email."

## 3. Setup (0:50–1:20)

**Visual:** paste Sheet URL, click **Test sheet access**, show success. Optionally show the AI-extraction step and **Skip**.

**Voiceover:** "The user pastes a Google Sheet URL or ID. We test access before saving. AI extraction is optional; skipping it still allows rule-based extraction."

## 4. Gmail read-only scope in action (1:20–1:50)

**Visual:** show test inbox with PO attachments, then click **Sync now**. Show local extraction progress and dashboard summary.

**Voiceover:** "The app lists matching messages and downloads only supported attachments for local parsing. It does not change labels, send messages, or delete anything."

## 5. Sheets scope in action (1:50–2:20)

**Visual:** open the target Google Sheet and show appended rows and single header row. Run sync again and show zero new rows.

**Voiceover:** "One row is appended per line item. The header is written once. Re-running the sync does not create duplicates."

## 6. Review and privacy close (2:20–2:50)

**Visual:** show a `needs_review` item or explain with a simulated quota notice, then show Settings provider/model dropdown.

**Voiceover:** "If an optional LLM hits a quota, the attachment is marked for review and the rest of the sync continues. Data leaves the machine only for Google APIs and, when fallback is enabled, the chosen LLM provider."

## 7. Close (2:50–3:00)

**Voiceover:** "Order Aggregator uses the least privilege needed: read-only Gmail and the selected spreadsheet. Contact `[PUBLISHER EMAIL]` for privacy questions."
