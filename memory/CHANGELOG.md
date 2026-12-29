# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-29 (26) — P10.7.1 Micro-Fix: Tata Inspection-Only OD (`13717`) & Header `HERO` Make (`13489`)
- **Tata AIG `Others (F)` Guard (`extract_policy_v2.py`):** Removed `Total Others Premium (F)` fallback so only `Vehicle Inspection Charges` is added to OD (`13503` stays `3987`, `13717` RSA ₹116 stays out of OD at `6848`).
- **Hero Make Header Guard (`extract_policy_v2.py`):** Normalized `HERO HONDA` → `HERO MOTOCORP` when schedule header prints `Make / Model / Variant HERO` (`13489` → `HERO MOTOCORP`, `13337` stays `HERO HONDA`).
- **Tests (`test_accuracy.py`):** Added both regression assertions inside `test_p10_7_precision_fixes()` (13/13 suites passed).

## 2026-12-29 (25) — P10.7 Precision Fixes: 7 Verified PDF Fixes + Regression Suite `[13/13]`
- **Financial & COMM PRE (`extract_policy_v2.py`):** Added Tata AIG 6-part `Vehicle Inspection Charges` / `Total Others Premium (F)` to OD (`13503` → `3987`) and excluded positive Terrorism Premium from SME Fire/Dwelling `COMM PRE.` (`13147` `948`, `13372` `3138`, `13316` `1484`, `13719` `26573`).
- **Vehicle Details (`extract_policy_v2.py`):** Preserved explicit `HERO HONDA` (`13337`) while bare `HERO` → `HERO MOTOCORP`, excluded doc title words + added 2–3 line wrapped Bajaj 2W `HONDA`/`ACTIVA` match (`13113`), added HDFC multiline `Cubic Capacity ... \n ... Seats` (`13126`), added Go Digit wrapped `Year of Regn./ ... 2018/--` (`13177`), and scanned after `&` for Shri Ram `SFC 407` (`13509`).
- **Tests (`test_accuracy.py`):** Added `test_p10_7_precision_fixes()` (`[13/13]`) covering all 7 fixes (13/13 suites passed).

## 2026-12-29 (24) — P10.6 Micro-Fix: Bajaj 2W-Only Guard (`13621`) & Tata AIG Floater Max Age (`13306`)
- **Bajaj Non-EV Guard (`extract_policy_v2.py`):** Scoped the 50–500 CC Petrol guard to Bajaj 2W policies only (`two[\s\-]*wheeler|\b2w\b|scooter|motor[\s\-]*cycle`), so `13621` (BMW I7 400 kW) stays `Electric` while `13113` (`TWO-WHEELER`, Activa 109 CC) stays `Petrol`.
- **Tata AIG Health Age (`extract_policy_v2.py`):** Changed Health Card and `Insured Persons Details` lookups from first match to `max()` across the section (up to `Nominee Details` / `Agent/Intermediary`), fixing `13306` Floater (`40` instead of Daughter `10`) while preserving `13651` (`26`).

## 2026-12-28 (23) — P10.5 Phase 3: Liberty/Magma/Bajaj/Digit/HDFC Vehicle Gaps, Total IDV & Final Push
- **Liberty (`extract_policy_v2.py`):** Allowed 2–3 line wrapped registration numbers in `get_reg()` (`13512` → `GJ01HU4605`), stripped `HATCH BACK` wrap noise on final Liberty model (`13465` → `SWIFT`), and added a post-`_clean_mm` `MARUTI/CELERIO` fallback (`13512` → `MARUTI` / `CELERIO`).
- **Magma, Bajaj, Go Digit & HDFC (`extract_policy_v2.py`):** Added Magma `Vehicle Make/Model` next-line model + `Vehicle Registration Date` year ignoring `IRDA` lines (`13598` → `CRETA` / `2022`), Bajaj 2W `NCB% CC/KW ...` row (`13113`), HDFC `Cubic Capacity` (`13126`), and Go Digit 2W `Variant (Sub-` / watermark-tolerant `Model/Vehicle` (`13103` → `CT100`, `13470` → `CB SHINE`).
- **Total IDV (`extract_policy_v2.py`):** Updated USGI CV `ACCESSORIES ACCESSORIES KIT` to return the rightmost total (`13433` → `4220000`), required 2+ currency amounts on Zuno `Year`/`st` row (`13514` → `202986`), and added Go Digit vertical component sum (`13459` → `631926`).

## 2026-12-28 (22) — P10.5 Phase 2: USGI NCB/CNG, Bajaj 2W Fuel, Chola/ICICI Expiry & Health Age
- **USGI NCB & Fuel (`extract_policy_v2.py`):** Added Nominee/NCB% row (`13735` → `45`), OD-ratio NCB fallback (`13330` `934/3734` → `25`), and explicit `m_us_cng` (`13735` extracts `CNG` → `portal_fuel='Petrol+CNG'`, keeping existing 4W CNG business rule intact).
- **Bajaj 2W Fuel/CC (`extract_policy_v2.py`):** Added `\b` boundary to `m_trans` fuel regex (stopped `2010\nElectrical` leak on `13113`, restoring `cc='109'`) and added safe 50–500 CC Petrol guard for ICE Bajaj 2W (`13113` → `Petrol`).
- **Start/Expiry Dates (`extract_policy_v2.py`):** Added ICICI Health `Policy Start Date & Time` match (`13769` → `25/12/2026` start, `24/12/2027` expiry; prevents Stamp Duty `04-Sep-2028` leak) and allowed spaces around `/` in Cholamandalam `from ... to midnight on` (`13570` → `21/12/2026`–`20/12/2027`).
- **Health Age (`extract_policy_v2.py`):** Added Tata AIG Health Card / `Insured Persons Details` (`13651` → `26`) and ICICI Health `DD-Mon-YYYY` member table eldest age (`13551` → `44`).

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
