# Project Map — Insurance Extractor Beta v4 Pro

> Simple plain-English guide to every folder, file, and connection in this project.

## 1. Tech Stack (Simple Overview)
- **Backend Server:** Python 3 + **Flask** (`app.py`, port `5052`) — reads PDFs, merges Gmail mail tokens, checks rules, writes Excel.
- **PDF & Image Tools:** `pypdfium2` + `pdfplumber` + `pdftotext` (read policy PDFs & render page images) and `Pillow` + `tesseract` (read cheque photos).
- **Excel Tool:** `openpyxl` — updates `data/AUTO_INWARD_SHEET.xlsx` without breaking Excel formulas.
- **Workstation Web UI:** Plain HTML + CSS + Vanilla JavaScript (`templates/index.html`, `static/css/workstation.css`, `static/js/*.js`) — no heavy React/Node build needed (stays fast on 8 GB RAM).
- **Chrome Extension (MV3):** JavaScript (`extension/`) — talks between **Gmail**, **mineinsu.com**, and **localhost:5052**.
- **Test Suites:** `test_system.py` (11 system checks) and `test_accuracy.py` (12 accuracy & workflow checks), run with `./venv/bin/python`.

---

## 2. Folder Structure
```text
insurance_extractor_v4_beta/
├── app.py                      # Main Flask startup file (registers 5 route groups, port 5052)
├── extract_policy_v2.py        # Multi-insurer PDF extractor engine + MIS row builder
├── routes/                     # Web & API endpoints grouped by feature
│   ├── extract_routes.py       # /extract-batch, PDF preview pages, Studio view
│   ├── case_routes.py          # Field edits, mail tokens, portal dropdowns, Reply All / Ask Missing
│   ├── excel_routes.py         # Excel row sync, settings (/api/settings), learned rules
│   ├── benchmark_routes.py     # Benchmark queue, ingest, replay, failure reports
│   └── ai_audit_routes.py      # AI Audit runs, UID queue, vault ingest & inline PDF serving
├── core/                       # Core brain & business logic (with root-level compatibility shims)
│   ├── agent_db.py             # Reads 199+ TPA codes, SM names, phones & emails from master Excel
│   ├── ai_audit_engine.py      # AI Audit run manager, UID queue (batch 12/15) & vault storage
│   ├── benchmark_engine.py     # Compares PDF extraction vs Excel ground-truth rows
│   ├── cheque_detector.py      # OCR for cheque photos (4 rotations, IFSC bank match, cheque no/date)
│   ├── comm_rules.py           # Commissionable Premium (COMM PRE) rules per product type
│   ├── excel_writer.py         # Safe Excel writer + persistent app settings (app_settings.json)
│   ├── extract_base.py         # Shared regex & helper utilities for insurers
│   ├── learning_engine.py      # Saves safe user corrections (make/model/sub_product/branch aliases)
│   ├── mail_parser.py          # Reads Gmail subject & body (TPA, CO, Discount, NCB, Fuel, Add-on)
│   ├── mis_builder.py          # Builds exact 38-column (A–AL) Excel row
│   ├── pdf_geometry.py         # Table/column spatial reader (prevents multi-column text mixing)
│   ├── policy_selector.py      # Picks New Policy PDF inside ZIPs (skips KYC/PAN/Quotes/Old policies)
│   ├── portal_vehicle_map.py   # Maps PDF vehicle make/model/product to mineinsu.com options
│   ├── runtime.py              # Shared paths, path-jail guard, safe ZIP unpack, temp cleanup
│   ├── session_db.py           # Built-in SQLite WAL store for crash-proof session & duplicate lookup
│   ├── session_manager.py      # Manages #1/#2 cases, edit diffs, ZIP export & session logs
│   └── validator.py            # Accuracy checks (OD+TP=Net, CO==COMM PRE, dates, 4W missing mail query)
├── static/
│   ├── css/workstation.css     # Dark workstation styles (Classic & Pro 3-Col layouts)
│   └── js/
│       ├── constants.js        # Sub-products & UI dropdown constants
│       ├── api.js              # Talks to Flask backend (/api/*), syncs live session & health logic
│       ├── card_renderer.js    # Builds each policy card, fields grid & validation banner
│       ├── portal_setup.js     # Dark searchable comboboxes for mineinsu Portal Setup
│       ├── modals.js           # Settings (3 tabs), Extraction Health, Benchmark, Custom Ask modals
│       ├── audit_dashboard.js  # Light-first AI Audit Suite dashboard (/audit) logic & XSS-safe diffs
│       └── workstation.js      # Top bar controls, Classic/Pro 3-Col view, Focus/All scroll
├── templates/
│   ├── index.html              # Main Workstation HTML shell
│   └── audit.html              # AI Audit Suite Dashboard (/audit)
├── extension/                  # Chrome MV3 Extension (load unpacked from this folder)
│   ├── manifest.json           # Extension permissions & script wiring (Gmail + mineinsu + :5052)
│   ├── background.js           # Message hub, download folder routing, MAIN-world click/date helpers
│   ├── shared/settings.js      # Shared toast & safeSendMessage guard
│   ├── gmail/audit.js          # 100% Read-Only Gmail Unique-ID Audit modal (view=pt + cache)
│   ├── gmail_content.js        # Gmail buttons (Send+Download, Batch IDs, Insert UID, Ask Missing)
│   ├── mineinsu_content.js     # Auto-fills Client Master, Policy Page 1/2/3, Top 50 UID capture, Benchmark
│   ├── popup.html & popup.js   # Quick status popup & automation toggles
│   └── styles.css              # Extension floating bar & modal styles
├── compare_excel/              # Standalone Excel vs PutUpRegister comparison tool
├── memory/                     # Persistent project memory for AI sessions (do not delete)
│   ├── WORKFLOW.md             # Operator profile & full step-by-step daily workflow
│   ├── PROJECT_MAP.md          # Tech stack, folders & module connections
│   ├── DO_NOT_BREAK.md         # Non-negotiable business, UX & safety rules
│   ├── AUDIT_RULES.md          # Locked audit & verification tolerances and HTML workbench rules
│   ├── STATE.md                # Current phase roadmap & next 3 tasks
│   ├── DECISIONS.md            # 1-line architecture/business reasons
│   └── CHANGELOG.md            # Last 10 verified change entries
├── test_system.py              # 11 automated end-to-end backend tests
└── test_accuracy.py            # 12 automated extraction, workflow & math tests
```

---

## 3. How Everything Connects (Step by Step)
1. **Gmail → Extension (`gmail_content.js` + `background.js`):**
   - Clicking **⚡ Send + Download Folder** sends the mail subject/body/date/thread URL to Flask `:5052` and downloads attachments (including single-attachment fallback) into `~/Downloads/insurance_cases_v4/<folder>/`.
2. **Backend Processing (`routes/extract_routes.py` → `extract_policy_v2.py` + `mail_parser.py` + `validator.py`):**
   - Unpacks ZIP bundles safely, `policy_selector.py` ignores KYC/Quotes and picks the New Policy PDF, extracts fields, optionally runs `cheque_detector.py` if cheque image exists, overrides/enriches with Gmail tokens, checks `comm_rules.py` & `validator.py`, and assigns `#1`, `#2`, etc.
3. **Workstation UI (`templates/index.html` + `static/js/*.js`):**
   - Shows policies in Classic or Pro 3-Col mode with PDF preview, searchable Portal Setup comboboxes, validation banners, 1-click `B → AL` copy, and Settings.
4. **Portal Automation (`mineinsu_content.js`):**
   - Reads active case from `:5052`, fills **Client Master** → **Policy Page 1** → **Page 2** → **Page 3 Upload** → saves (or holds based on toggle) → verifies row in **Top 50 Records** → captures **Unique ID** → sends Unique ID back to `:5052` (`excel_writer.py` updates `data/AUTO_INWARD_SHEET.xlsx`) and prepares **Gmail Reply-All** with pure Unique ID (plus accepted CO / extra msg if set).

---

## 4. Ignored Local-Only Folders (Not in Git)
- `sessions/`, `data/`, `backups/`, `temp_uploads/`, `venv/` (symlink to `v2/venv`), `compare_excel/old|new|reports/` — kept on local PC only so private client PDFs, Excel sheets, and large registers never go to GitHub.
