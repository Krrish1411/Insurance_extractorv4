# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-29 (30) — Wave 1 Delta Fixes (Phases 1–3, Pushed to `origin main`)
- **Phase 1 (`2bd690d`, `extract_policy_v2.py`):** Tata AIG Health `13188` columnar intermediary & Net/Gross table, `13205` insured-member SI (`1000000`), Go Digit 2W SA TP `13221` invoice-row Net/TP (`1014`), Tata AIG 4W `13239` top-anchored IDV (`447120`), and Oriental Health `13220` client name (`PATEL PRADIP G.`).
- **Phase 2 (`5b26c14`, `extract_policy_v2.py`, `core/portal_vehicle_map.py`):** Added `X{5,}` masked-token guard + `_is_valid_engine_or_chassis()` sweep across `get_engine_chassis()`, fixed Tata AIG `13194` `Engine No. /Motor No. (For 49821` regex, added Kotak labeled engine/chassis, lowered Go Digit chassis min length to `5` (`13103`), moved Bajaj 2W 2-line wrapped chassis/engine (`13184`) ahead of generic fallbacks + added `m_bj_wrap` `ACTIVA`, widened SBI CV `&` to same-line, and added `("TAFE", "MF10351035DI")` → `("MASSEY FERGUSON", "MF 1035 DL")` (`13234`).
- **Verification:** `py_compile`, inline assertions (7/7), `test_accuracy.py` (14/14), and `test_system.py` (12/12) passed. Raw Wave 1 PDFs at `/home/comrade/Downloads/Entry/audit_vault/2026-12/` are outside the sandbox.

## 2026-12-29 (29) — Wave 1 Surgical Fixes (Phases 1–4, Pushed to `origin main`)
- **Phase 1 (`9e887ab`, `extract_policy_v2.py`):** Tata AIG Health full-text `Net`/`Gross`/`Sum Insured`, Tata AIG 4W `Total IDV` & strict Section B TP, Go Digit 2W SA TP Net `1014`, Oriental Health Issue-Office-free `sum_idv` & printed/completed-year `age`, Liberty Health parenthesized `start_date` (Stamp Duty excluded).
- **Phase 2 (`27e5018`, `extract_policy_v2.py`):** `_fix_intermediary()` newline/label stripping + Tata AIG Health & Chola CV 3-word intermediary; global no-space salutation strip + Bajaj single-line `Proposer Name`/`Dear`, Shriram wrapped surname, Tata AIG 2W `Hi MR.` (blocks `Unlock`), Oriental trailing initial.
- **Phase 3 (`309c776`, `extract_policy_v2.py`):** `_is_valid_engine_or_chassis()` boilerplate/prefix guard + short 5–8 char IDs, SBI CV `&` pair, Bajaj wrapped chassis, Shriram `ATUL AUTO`/`ATUL SHAKTI`, Tata `Hire Purchase` clip, USGI `MAHINDR` bleed strip, Bajaj `ACNCB` reject + `gusto` in `get_tw_type()`.
- **Phase 4 (`2ce461f`, `core/portal_vehicle_map.py`, `extract_policy_v2.py`):** Added 11 canonical `portal_model` aliases and mapped `HYBRID`/`PETROL HYBRID`/`STRONG HYBRID` → `portal_fuel='Petrol/Hybrid'`.

## 2026-12-29 (28) — `/audit` Pre-Flight 4-Source Tweaker, Local PDF Folder & Cloud Wave Launcher (Phases 1–4)
- **Fresh Audit Baseline (`memory/AUDIT_RULES.md`, `core/ai_audit_engine.py`):** Replaced stale suppression rules with the fresh Raw-Diff Baseline (`PDF = God`, Zero Silent Suppression, 4-Way Blame, Gmail Subject Hygiene) and stripped hardcoded tolerance lists from prompts.
- **Pre-Flight, Local PDF Folder & Cloud Pack (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Added `~`-jailed recursive `local_pdf_dir` lookup, 7-bucket 4-source alignment matrix with atomic overrides (`excluded_dates`, `included`, `manual_gmail_subject`, `skip_mail_check`), clean `cloud_audit_pack/` (`clean_manifest.json` + `AUDIT_RULES.md`), and `get_cloud_wave_prompt_text()`.
- **UI & Tests (`templates/audit.html`, `static/js/audit_dashboard.js`, `test_system.py`):** Added Step 1 folder config, Step 2.5 Pre-Flight Tweaker card, Primary Cloud Gemini Wave Launcher (Antigravity Commander collapsed under `<details>`), script bump `?v=3.0`, and `[Test 12]` verifying all behaviors cleanly in isolated temp dirs.

## 2026-12-29 (27) — P10.8: Preserve 4W `CNG` Fuel for Excel (Portal Keeps `Petrol+CNG`)
- **Extractor & Session Sync (`extract_policy_v2.py`, `core/session_manager.py`):** Kept `fuel = 'CNG'` for 4W CNG policies (`13735`, `13726`) instead of overwriting to `'Petrol'`, while preserving `portal_fuel = 'Petrol+CNG'` for MineInsu portal autofill.
- **Tests (`test_accuracy.py`):** Added `test_p10_8_cng_fuel_preservation()` (`[14/14]`, 14/14 suites passed).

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
