# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-28 (21) — P10.5 Phase 1: Fix `13769`/`13580` Regressions, USGI Models, ICICI PA & Agency Names
- **ICICI Sub-Product (`extract_policy_v2.py`):** Narrowed `accident suraksha` rule (so `13769` Elevate Family Floater is no longer hijacked), required Accidental Death / PTD / PPD on `4172/`/`Family Shield` for `Health - PA - Accedent Suraksha` (`13353`), and added `Elevate` (`\belevate(?:\b|_)`) Health Family/Individual match.
- **USGI Models & VIN Stripping (`extract_policy_v2.py`):** Replaced VIN-prefix rejection with 9+ char alphanumeric VIN/engine/chassis token stripping in `m_us_md`, `_above`, and `_clean_mm` (fixes `13580` `SELTOS` incl. `G4FLLV09813`), added `Make / Model` slash regex, and added backwards wrapped-table lookback above the `GJ...` row (fixes `13330` `CARENS` and `13680` `EXTER`).
- **Agency Names (`extract_policy_v2.py`):** Allowed 0–2 intermediate/blank lines for ICICI Health 2-line split (`13551`) and Go Digit SME Partner block (`13587`, `13751`, `13744`, horizontal `[ \t]+` only so `\nPartner Contact` cannot leak), and added ICICI `Agent / Broker / Intermediary Details` split-name match (`13353` → `JIGNESH KANTILAL PATEL`) with newline-safe fallback.

## 2026-12-28 (20) — Phase 08 (Wave C Finale): SBI NCB, Liberty Expiry & Scanned Guard + Push #3
- **SBI Current NCB (`extract_policy_v2.py`):** Checked Page-1 `NCB (%)` in `schedule_text` before Page-4 Previous Policy `No Claim Bonus %` in `get_ncb()`.
- **Liberty Wrapped Expiry (`extract_policy_v2.py`):** Added parenthesized `Period of Insurance ... To ... (DD/MM/YYYY)` matcher for Liberty in `get_expiry()`.
- **Scanned PDF Flag (`extract_policy_v2.py`):** Added `is_scanned_pdf=True` (`needs_ocr=True`, `ocr_warning="Scanned image-only PDF"`) to the scanned early-return dict and `is_scanned_pdf=(len((text or "").strip()) < 40)` to the normal return dict in `extract_all()`.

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
