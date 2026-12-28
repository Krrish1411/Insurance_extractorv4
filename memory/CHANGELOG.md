# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-28 (19) — Phase 07 (Wave B Finale): ICICI `Motor - PA` & `Family Shield` + Push #2
- **ICICI `Motor - PA` (`extract_policy_v2.py`):** Added CPA Owner-Driver rule (`compulsory personal accident` / `cpa owner-driver` / `cpa (owner-driver)`) → `("Motor - PA", "Motor")` at the top of the ICICI block in `get_sub_product()`.
- **`Family Shield` Individual vs Floater (`extract_policy_v2.py`):** Replaced bare `'family' in low` check with `\bfloater\b|\bfamily\s+floater\b`, returning `"Health - Indvidual"` (matching `static/js/constants.js`) for Individual policies.

## 2026-12-28 (18) — Phase 06 (Wave B): Bajaj `GPG/PPG` & Schedule `Expiry` Anchor
- **Sub-Product (`extract_policy_v2.py`):** Mapped `Global Personal Guard` and `Premium Personal Guard` to `("Health - PA - GPG / PPG", "Health")` in `get_sub_product()`.
- **Expiry Anchor (`extract_policy_v2.py`):** Added Bajaj-specific schedule expiry matcher in `get_expiry()` stripping `previous policy` / `prev. policy` / `expiring` lines before reading `Expiry Date`.

## 2026-12-28 (17) — Phase 05 (Wave B): `get_sum_insured()` 35L Typo, Hijack Fix & Bajaj WC/Marine
- **Explicit Labels First (`extract_policy_v2.py`):** Added Bajaj Marine (`Sum proposed for Insurance`), Bajaj/Go Digit WC (`Total Declared wages`), and explicit `Total Sum Insured` / `Limit of Indemnity` / `Sum Insured Opted` / `Accidental Death Benefit` before hardcoded fallbacks.
- **Typo & Fallback Order (`extract_policy_v2.py`):** Split `'35,00,000'` (`'3500000'`) from `'3,50,00,000'`/`'35000000'` (`'35000000'`) and moved the hardcoded amount list after `m_icici_si`.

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
