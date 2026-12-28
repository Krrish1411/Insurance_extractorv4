# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-28 (16) — Phase 04 (Wave A Finale): Oriental & Chola + Push #1
- **Policy Numbers (`extract_policy_v2.py`):** Added Oriental (`Policy No. : ...`) and Cholamandalam (`Policy/Certificate Number: ...`) matches in `get_policy_no()` before the generic fallback.
- **Oriental Health Premium (`extract_policy_v2.py`):** Added `Gross Premium : ...` fallback in `get_premiums()` setting `net` and `gross` when `net` is blank.

## 2026-12-28 (15) — Phase 03 (Wave A): Zuno `SmartDrive` TP & Net
- **Zuno `SmartDrive` Labels (`extract_policy_v2.py`):** Added `TOTAL SECTION I, II AND III PREMIUM` (`tp`) and `TOTAL PREMIUM (SECTION I + II + III + IV)` (`net`) inside the Zuno `get_premiums()` loop.

## 2026-12-28 (14) — Phase 02 (Wave A): Tata AIG 2026 Redesign
- **Vehicle Fields (`extract_policy_v2.py`):** Added colon-separated `Make/Model/Variant:`, `Mfg Year:`, and `CC/ KW:` lookups under Tata AIG in `get_vehicle()` while preserving pre-15-Dec patterns.
- **Swapped Sections (`extract_policy_v2.py`):** Added mid-Dec 2026 Tata AIG handler in `get_premiums()` mapping `Total Liability Premium (A) + Total Legal Liability Premium (B)` → `tp` and `Total Own Damage Premium (D)` → `od`.

## 2026-12-28 (13) — Phase 01 (Wave A): Go Digit Name, Mfg Year & Offset OD/TP
- **Go Digit Name Guard (`extract_policy_v2.py`):** Added left-column `m_dg_lr` regex in `get_name()` to capture insured name before `Partner Name` / second `Name` column on 2-column rows.
- **Go Digit Mfg Year & OD (`extract_policy_v2.py`):** Added `Year of Manufacture` regex in `get_vehicle()` and broadened `Own Damage Premium` fallback regex in `get_premiums()` to handle `` ` `` / `₹` / `Rs.` glyph variants without matching `Basic` or `Total` lines.

## 2026-12-28 (12) — Hotfix Phase 2: `AUDIT_RULES.md`, Calibrated Prompts & HTML Workbench
- **Permanent Rulebook (`memory/AUDIT_RULES.md`):** Locked financial/math tolerances (`₹5` rounding, `<= ₹200` Excel `OD + TP`, 3W/CV Portal GST exception, 15/12/2026 Tata AIG `Others (D)` cutoff), Schedule-only/Package NCB rules, Mail-priority Fuel split, Portal dropdown flexibility, Pending/Endorsement info tags, and HTML Workbench requirements.
- **Prompt Calibration (`core/ai_audit_engine.py`):** Wired `memory/AUDIT_RULES.md` into `_render_batch_prompt_md()`, `get_commander_prompt_text()`, and the Subagent Task Template.
- **HTML Report Workbench (`core/ai_audit_engine.py`):** Upgraded `export_audit_report_html()` with Gmail Subject + safe `http(s)` `📧 Open Mail` link, 1-click Local `📄 PDF` link, per-row `⏳ Pending` / `✅ Fixed` / `👍 Accepted` selector + Operator Note textarea persisted in `localStorage` (`audit_notes_<run_id>`), subtle green/blue row tinting, and `💾 Export Notes JSON` / `📂 Import Notes JSON` buttons.

## 2026-12-28 (11) — Hotfix Phase 1: Numeric Zero, `PETROL/CNG` Split & Schedule-Only NCB
- **Benchmark Zero Guard (`core/benchmark_engine.py`):** Replaced `val or ""` with explicit `if val is None:` in `_to_num_str()` and `_norm_text()` so numeric `0` (`NCB = 0`, `OD = 0`, `TP = 0`) is preserved as `"0"` instead of becoming blank `""`.
- **Bi-Fuel Mail Split (`core/mail_parser.py`):** Initialized `"portal_fuel_hint": ""` in the default result dict (fixed `KeyError` on non-bifuel subjects like `CNG`) and kept `PETROL/CNG`-style tokens intact before splitting remaining `/` tokens (like `PETROL/SCOOTER`).
- **Schedule-Only NCB (`extract_policy_v2.py`):** Updated `get_ncb(text, company="", pages=None)` (supporting both bbox dict pages via `clean_horizontal_text()` and plain string lists), restricted Tata AIG NCB lookup to the first 2 pages, blocked `Bonus Discount` on Commercial Vehicle documents, expanded `clean_ncb` boilerplate filters, and passed `company`/`pages` from `extract_all()`.

## 2026-12-28 (10) — Upgrade: Dynamic AI Audit Suite, Batch-34 Fix, Travel Multi-Entry Sync & Reports
- **Gmail Multi-Entry Travel UID Sync (`extension/gmail/audit.js`):** Fixed recursive `setAuditCache()` bug, added `getExpectedEntryCount()` + `isTravelOrMultiEntrySubject()` + `extractUniqueIdsFromMessageText()` (captures `NAME = UID` replies up to 50 lines while rejecting `CO`/`IDV`/`NET`/financial keys), full-thread multi-reply scan, partial multi-entry warnings, and `multi_entry_count` / `sibling_uids` metadata.
- **Async Batch Builder & Reports (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Added per-PDF `try/except` fault isolation (`extractor_error` + `needs_pdf_vision`), stale batch cleanup (preserving `results/`), thread-safe async job manager + `GET /build-progress`, `GET /commander-prompt` (`wave_size` 2–4 with Multi-Entry Travel rule), `insurer_summary`, and `GET /export-report?format=xlsx|html` (styled 5-sheet Excel + XSS-escaped printable HTML).
- **Dynamic `/audit` Dashboard (`templates/audit.html`, `static/js/audit_dashboard.js`):** Added live build progress bar with ETA & button locking, built-in Master Commander launch card (copy/preview/download), 5s Live Sync watcher (default ON), batch review progress bar, KPI cards, expandable Insurer Breakdown, and 1-click `.xlsx`/`.html` exports (`?v=2.0`).

## 2026-12-28 (9) — Upgrade: Per-Run Audit Excel A-to-Z, Pending-Policy Split & Skip Report Button
- **Per-Run Excel Picker (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Added `_run_excel_path()`, `resolve_run_excel_path()`, `save_run_excel()`, and `POST /api/ai-audit/upload-excel`; wired queue & batch builder to use the uploaded run workbook automatically.
- **Extension Skip Split & UI (`extension/mineinsu_content.js`, `extension/background.js`, `templates/audit.html`, `static/js/audit_dashboard.js`):** Split `NO_PDF_UPLOADED_PENDING_POLICY` (amber badge, excluded from Retry copy) vs `UID_ROW_NOT_FOUND_ON_PORTAL` (red badge), added `All UIDs in Audit Excel (A-to-Z)` default mode selector, added `⚠️ Skip Report` button opening `/audit#skipped-panel` (auto-expands), and added `📂 Upload Audit Excel (.xlsx)` in Step 1.

## 2026-12-28 (8) — Hotfix: Exact Skip Tracker & Missing-Row Report (`/audit`)
- **Backend Skip Report (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Tracked `BLANK_UNIQUE_ID`, `NON_NUMERIC_UNIQUE_ID`, and `DUPLICATE_UNIQUE_ID` rows in `_load_excel_rows_minimal(..., return_skipped=True)` plus `out_of_range_count`, persisted `skipped_report.json`, added `record_download_skip()` + `POST /api/ai-audit/log-skip`, auto-cleared UIDs on successful retry in `register_audit_pdf()`, and exposed `skipped_report` in `get_run_status()`.
- **Extension & Dashboard (`extension/background.js`, `extension/mineinsu_content.js`, `templates/audit.html`, `static/js/audit_dashboard.js`):** Logged all 3 MineInsu audit skip paths via `AI_AUDIT_LOG_SKIP`, and added a collapsible XSS-safe Skipped / Missing Rows table with 1-click **Copy Skipped Download UIDs (for Retry)**.

## 2026-12-28 (7) — Hotfix: Cheque Amount Fallback & TP Conversion NCB Blank
- **Cheque Amount Excel Sync (`core/mis_builder.py`, `core/session_manager.py`, `static/js/card_renderer.js`, `static/js/workstation.js`):** Defaulted blank `chq_amount` to `total_pre` for `CHEQUE` rows (both backend Col Z and local preview), and called `syncFieldBackend(fileId, 'chq_amount', ...)` when switching `payment_mode` to `CHEQUE`.
- **TP NCB Blank (`core/mis_builder.py`, `core/session_manager.py`, `static/js/workstation.js`):** Cleared `ncb` and skipped `ncb_hint` backfill whenever `sub_product` is TP (`sa tp`, `liability`, `tp only`, or `\btp\b`), while keeping Motor/Commercial Package `NCB = "0"` intact.
