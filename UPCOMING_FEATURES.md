# Upcoming Features & Automation Roadmap (`Insurance Extractor V3 Pro`)

> Saved from chat roadmap — ready to implement on demand whenever you ask.

---

## 1. One-Click / Auto File Upload on `mineinsu.com` Page 3 (`Document Upload`)
Based on the Page 3 flow (`Document Type` → **Policy** vs **Other Documents** → Upload → wait green → **Save**):

- **Recommended Option A — `DataTransfer` Blob Auto-Attach (Zero Browser Banner)**:
  1. `app.py` adds `/api/case/<file_id>/attachment-blobs` returning file bytes for the selected **Policy PDF** and each file in **Other Documents** (`~/Downloads/insurance_cases/<folder>/`).
  2. On Page 3, extension selects `Policy` radio → injects the Policy PDF `File` object into `<input type="file">` via `DataTransfer()` → clicks Upload → waits for green uploaded status.
  3. Switches radio to `Other Documents` → injects ALL remaining supporting docs (`PAN`, `RC`, `Old Policy`, JPGs, etc.) → clicks Upload → waits for all uploads to finish cleanly.
  4. Clicks **Save** → clicks **View Top 50 Records** → cross-checks Policy No + Name + Expiry + Premium → captures Unique ID → updates Master Excel + Reply All!
- **Alternative Option B — `chrome.debugger` (`DOM.setFileInputFiles`)**:
  - Uses Chrome DevTools Protocol to bind local file paths directly into `<input type="file">`. Useful fallback if `mineinsu.com` uses a non-standard upload control that ignores `DataTransfer`, though Chrome shows a temporary debugging banner while attaching.

---

## 2. Hands-Free **Autopilot Queue** (With Smart Human-in-the-Loop Safety Pauses)
Queue `#1, #2, #3...` from Gmail and click **Start Autopilot**:
- Drives **Client Master → Page 1 → Page 2 → Page 3 Upload → Save → Top 50 Capture → Master Excel → Next Policy** automatically.
- **Smart Safety Pause Gates** (stops cleanly and alerts with a sound/notification instead of ever saving bad data):
  1. **Client / Group Code not found** after 5s wait + clear/re-paste retry.
  2. **Final Premium Mismatch** (`|Portal Final Premium - PDF Total| > ₹3`) or CO vs COMM PRE mismatch.
  3. **Missing Required Field** (e.g. Chassis No missing, or Make/Model dropdown couldn't match).
  4. **Duplicate Multi-User Row Check** mismatch in Top 50 Records.

---

## 3. Gmail Inbox Batch Grabber & 1-Click Auto-Reply All
- **Inbox Batch Grabber**: Add checkboxes/selection button in Gmail Inbox view to click **`⚡ Queue Selected (5)`** cleanly into `#1`–`#5` sequentially.
- **Auto Reply-All Option**: Toggleable setting to automatically open & send (or pre-draft) the pure Unique ID reply (`13001`) on Gmail as soon as Unique ID is captured on `mineinsu.com`.

---

## 4. Live Master Excel Comparison View inside Workstation
- Dedicated **`📊 Master Excel Viewer`** modal/tab in `localhost:5051` displaying the latest 25 rows from `data/AUTO_INWARD_SHEET.xlsx` in-browser (highlighting any rows missing `Unique ID`, `TPA`, or having CO differences) without opening Excel/LibreOffice separately.


---

## 5. End-of-Day Reconciliation Check
- One-click end-of-day audit comparing all policies processed in the session against `AUTO_INWARD_SHEET.xlsx` to flag any row missing a Unique ID, `Discount %`, `Office Remark`, or having a `COMM PRE` mismatch before closing.

## 5. Portal `PutUpRegister.xls` vs Master Excel (`.xlsx`) Compare (`compare_excel/`)
- **Goal:** Upgrade `compare_excel/compare_excels.py` to also parse MineInsu's HTML-table `.xls` export (`PutUpRegister.xls`) and compare it directly against Master `.xlsx` (`NOV/DEC INWARD SHEET.xlsx`) by `Unique ID` / `Policy No.` — flagging policies missing in MineInsu, extra in MineInsu, or having amount/make/model/date mismatches.

## 6. Gmail Client/Unique ID Reply Audit (`extension/gmail_content.js`)
- **Goal:** Check sent/processed Gmail threads to verify no mail was missed or forgotten when replying with the MineInsu `Unique ID` / `Client ID`, flagging any unreplied threads cleanly.

## 7. Exact MineInsu GST Calculation Preview (`myFunc()` & ₹2–4 Tailoring)
- **Goal:** Mirror MineInsu's exact `myFunc()` GST/Total formula (5% GCV TP, 12%, 18%, 0% Health) inside Studio/Extractor so ₹2–4 rounding differences are auto-tailored and shown before opening the portal.

## 8. Benchmark "Auto-Fix Excel" Export (Tailored)
- **Goal:** Export a clean **Suggested Excel Corrections** sheet from Benchmark failures (`benchmark_failures.jsonl`) so user-approved Excel typos (e.g. `BIKE` → `SCOOTER`, US dates) can be reviewed and applied cleanly.

*(Note: Hands-Free Autopilot `#3` above will also be tailored specifically to pause only on user-defined guards.)*
