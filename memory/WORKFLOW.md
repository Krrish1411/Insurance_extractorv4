# Operator Profile & Daily Workflow — Insurance Extractor Beta v4 Pro

> Who the operator is, how daily work arrives, and exact step-by-step usage of this tool from Gmail to Excel and `mineinsu.com`.

---

## 1. Who the Operator Is & Daily Setup
- **Role:** Insurance Inward / Back-Office Executive handling daily Motor (`2W`, `4W`), Commercial (`CV`), Health, and SME policy entries from field agents / BAs (`TPAxxxx` codes, branch `AHMEDABD`).
- **System:** Non-coder running on an **8 GB RAM CachyOS Linux PC** — needs simple, fast, reliable tools with zero heavy builds or RAM bloat.
- **Core Rule:** **100% Accuracy First.** A single wrong digit (`Policy No`, `OD`, `TP`, `Net`, `Total`, `IDV`, `Expiry`, `COMM PRE`, `Unique ID`) costs money — holding for confirmation is always better than silent wrong automation.
- **Daily Workspace Tools:**
  1. **Gmail** (`mail.google.com`, sometimes multiple accounts `/mail/u/<N>/`) — incoming policy mails from agents + outgoing Unique ID replies.
  2. **Local Flask Workstation** (`http://localhost:5052`) — PDF extraction, cross-check, editing, and Excel sync (`./venv/bin/python app.py`).
  3. **Agency Portal** (`mineinsu.com`) — Client Master, Policy Page 1/2/3 entry, and Unique ID generation.
  4. **Chrome MV3 Extension** (`extension/`) — connects Gmail ↔ `localhost:5052` ↔ `mineinsu.com`.

---

## 2. How Policy Work Arrives (Input Format)
- Agents email issued Policy PDFs (or `.zip` bundles containing New Policy PDF + KYC docs like PAN/Aadhaar/RC + Old Policy + sometimes Cheque photos).
- **Mail Subject Format (`=` or `-` separated tokens):**
  `GJ18EF5637=TPA0018=FRESH=CO-9,634=Private CaR=OD=DIESEL=LIBERTY=95%=WITH ADDON/NCB=20%`
- **Mail Body:** Can include extra context like `"no idea about discount"`, fuel corrections, `"ALREADY DONE"`, or reply threads with missing details.

---

## 3. End-to-End Daily Workflow (Step by Step)

```text
1. Gmail Inbox (Agent Mails)
     │  Click "⚡ Send + Download Folder" (or "All Unread" / "Send Checked")
     ▼
2. Chrome Extension + Localhost (:5052)
     │  Unzips bundle, skips KYC/Quotes/Old Policy -> picks New Policy PDF
     │  Extracts PDF + Cheque OCR + merges Mail tokens (CO, TPA, Fuel, Dis, Add-on)
     ▼
3. Workstation Review (http://localhost:5052)
     │  Operator checks PDF vs extracted fields (Classic or Pro 3-Col Focus/All)
     │  Verifies OD+TP=Net, CO==COMM PRE, Portal Setup, Ask Missing / Accept CO Diff
     ▼
4. mineinsu.com Portal Entry (Driven by Extension)
     │  Client Master (Group Code) -> Page 1 -> Page 2 -> Page 3 (Policy + Other Docs)
     │  Save -> View Top 50 Records (verify Policy No + Name + Expiry + Premium)
     ▼
5. Unique ID Capture & Master Excel Sync
     │  Captures Unique ID (e.g. 13211) -> updates data/AUTO_INWARD_SHEET.xlsx
     │  (or 1-click Copy B -> AL with Col F VLOOKUP blank)
     ▼
6. Gmail Confirmation Reply + Audit
     │  "↩️ Insert Unique ID" / "Batch IDs" replies with UID (+ accepted CO if set)
     │  "🔍 Audit IDs" (100% read-only) verifies no mail was missed
     ▼
7. End Session ("🔚 End Session")
        Syncs final Excel rows, adds 1 blank separator row, cleans runtime temp folders
```

### Step-by-Step Details of How the Operator Uses Every Feature
1. **Gmail Intake (`gmail_content.js` + `background.js`):**
   - Opens an email thread (or selects unread inbox mails) and clicks **`⚡ Send + Download Folder`**.
   - Even if the email has only **1 attachment** (no "Download all" button), the extension triggers the single download and routes files into `~/Downloads/insurance_cases_v4/<seq>_<DD-MM-YYYY>_<REG>_<TPA>/`.
   - ZIPs unpack cleanly; `policy_selector.py` chooses only the newly issued Policy PDF for extraction while keeping KYC/RC/PAN in `Other Documents` for portal Page 3 upload.

2. **Workstation Check & Missing Info Handling (`localhost:5052`):**
   - Views cards in **Classic** or **Pro 3-Col** (`🎯 Focus` / `📜 All`), opens **`Open PDF`** first (and **`Open Mail`** on the configured Gmail account index if needed).
   - **Agency Premium Rules Checked Automatically:**
     - **TP** = Section 1 (Basic TP) + Section 2 (LL) + Section 3 (PA Cover) — combined (`Other TP` is NOT split).
     - **OD** = Section 4 (Basic OD) + Add-On + Inspection / Others — combined.
     - **`OD + TP == Net Premium`** within configured rupee tolerance (`amount_tolerance_rs`, default `₹2`).
     - **`COMM PRE`** (`4W Package = OD`; `2W / SA OD / SA TP / CV / SME / Health = Net`).
   - **4W Missing Details:** If `Discount %` or `WITH ADD ON / WITH OUT ADD ON` is missing, Workstation shows **1 combined question** (`❓ Ask Missing` or custom edited question) — **never** includes CO amounts in missing-detail asks.
   - **CO Difference:** If `Mail CO ≠ COMM PRE`, operator either fixes the field or ticks **Accept CO Diff** (so `CO = <actual>` automatically attaches to the Unique ID reply).
   - **Health & Travel:** 1-member health auto-switches to `Individual` / `Family Individual`; Travel excludes broken `Floater` buckets; `PORTAL SETUP` uses searchable dark comboboxes without blindly auto-picking the wrong product.
   - **Cheques:** If a cheque image or cheque mode is active, Workstation shows `CHEQUE`, Bank, Date, Cheque No clearly for verification before portal entry.

3. **`mineinsu.com` Automated Portal Flow (`mineinsu_content.js`):**
   - **Client Master:** Fills Insured Name + TPA Mobile/Email (`N/A` or blank Mobile/Email allowed), saves/picks latest **Group Code**.
   - **Policy Page 1:** Enters Group Code (MAIN world), Policy Type, Company, BA Name (TPA), mapped **2W (`Two Wheeler ...`, never `Bike ...`)** or **4W (`Private Car ...`)** product, Indian **`DD-MMM-YYYY`** Flatpickr dates, `Basic/OD`, `TP`, `NCB` (`0` for blank Package), `Discount %`, and `Payment Type`.
   - **Policy Page 2:** Fills **`TOTAL IDV / SA*`** (`0` for TP policies on portal, while Excel `Col AG` stays blank `""`), Make/Model (`HONDA` 2W → `HONDA SCOOTER`), Reg No, Fuel (`Petrol+CNG` for 4W CNG), Year, CC/GVW, Engine & Chassis No.
   - **Policy Page 3:** Uploads Policy PDF under `Policy` radio, then remaining files under `Other Documents`, waits green, and **Saves** (or pauses for manual check based on toggles).

4. **Top 50 Verification, Excel Sync & Gmail Reply:**
   - Because teammates also enter policies simultaneously, extension verifies **Policy No + Name + Expiry + Premium** in **Top 50 Records** before capturing the **Unique ID**.
   - Writes/updates **`data/AUTO_INWARD_SHEET.xlsx`** (preserving formulas and `Col F` VLOOKUP), or copies `B → AL` cleanly (`Engine`/`Chassis` excluded from Excel).
   - Back on Gmail, **`↩️ Insert Unique ID`** or **`Batch IDs`** posts a clean Reply-All with the Unique ID digits (with duplicate-reply protection).

5. **Read-Only Audit & End of Day:**
   - Operator runs **`🔍 Audit IDs`** across any date range (`Inbox` or `All Mail`) — reads `view=pt` fast without changing unread status, skips self-sent `INWARD SHEET` and `ALREADY DONE` threads, checks only operator replies, and flags any thread missing a Unique ID.
   - Clicks **`🔚 End Session`** so Master Excel gets a clean 1-row blank separator before the next session and temporary downloads/session caches clear safely.
