# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-30 (37) — MineInsu Health `Family Floater` / `Individual` Select2 Fix (`extension/mineinsu_content.js`)
- **Select2 No-Search-Box & Fallback Queries:** Updated `selectDropdownSmart()` to read `getVisibleChoices()` immediately before checking `.select2-search__field` (fixes short 2–3 option Select2 dropdowns with `minimumResultsForSearch: Infinity`), build deduplicated queries (`directOpt`, `searchText`, `candList`), and continue past 0-result queries.
- **Health Intent & Re-Verify Guard:** Hardened `resolvePortalProductRule()` Health Floater vs Individual detection (validating `pm.insurance_sub_type` matches intent), replaced the inverted `=== "Family Individual"` ternary with `pickHealthSubType()` using `/individual/i.test(...)`, clean `24 × 180ms` polling without premature mutation, retry if unselected, and post-`Product Name` reset re-verification guard.
- **Learner Upgrade:** Included `insurance_sub_type` in `SAVE_PORTAL_MAPPING` when the user manually selects `Product Name` or `Insurance Sub Type`.

## 2026-12-29 (36) — Wave 4 Final Surgical Fixes (`extract_policy_v2.py`, Pushed to `origin main`)
- **Royal Sundaram `Car Shield` (`13816`, `13834`):** Added `TOTAL PREMIUM (Sec -IV)` / `NET PREMIUM (Sec I...IV)` (with `[^\n]*?` for nested `III(I)`) / `TOTAL PREMIUM PAYABLE` + `tp = net - od` and explicit `get_sub_product()` `Motor - 4w Package` rule.
- **ICICI, USGI, Shriram, Zuno & Go Digit:** Added ICICI Health `10\d{10}` `policy_no` before `1000\d{8}` (`13761`), ICICI space-split 17-char VIN (`13798`), USGI inline-engine + L-1/L+1 wrapped chassis (`13735`), Shriram inline `& chassis` (`13797`), Zuno explicit labeled `Engine`/`Chassis` before merged table cells (`13805`), and Go Digit `len(chassis) == 16` guard (`13361` → `MBHCZCB3SMM924886`).
- **Verification:** Live `extract_all()` passed **39/39 checks (0 failures)** across Wave 4 + Waves 1–3 regression guards, `test_accuracy.py` (14/14), and `test_system.py` (12/12).

## 2026-12-29 (35) — Wave 3 Delta Fixes (`extract_policy_v2.py`, Pushed to `origin main`)
- **Malformed Xref Fallback (`extract_text()`):** Added `result.stdout.strip()` guard and `pdfplumber` fallback so Shriram PDFs with broken xref/trailer tables (`13569`, `13653`, `13655`) extract full text instead of returning `scanned_manual_required=True`.
- **Shriram `13653` & Go Digit `13361`:** Relaxed `m_sr_yr2` space separator to `[ \t]+` (`13653` → `2016`), and made `\d{1,3}` optional on `m_dg_ch_wrap17` (`13361` → 17-char `MBHCZCB3SMM924886`).
- **Verification:** Live `extract_all()` passed **4/4 PDFs (0 failures)**, `test_accuracy.py` (14/14), and `test_system.py` (12/12).

## 2026-12-29 (34) — Wave 3 Surgical Fixes (`extract_policy_v2.py`, Pushed to `origin main`)
- **Tata AIG (8 UIDs):** Added `Engine Number/Motor Number (For EV):` match fixing `13503`, `13531`, `13585`, `13603`, `13632`, `13640`, `13647`; moved `liability only` check above `'610' in low and 'standalone'` (`13596` → `Motor - SA TP - 2w`, `tp='714'`, `od=''`).
- **Bajaj, Magma, ICICI & Liberty:** Added Bajaj Travel `USD 100000` SI (`13546`), `ATHER ENERGY` / `450 X` / `Electric` pre-return recovery (`13608`), Magma full slash `policy_no` before Go Digit regex (`13598`), ICICI Fortuner `2.8`/`1GD` → `Diesel` (`13619`), Liberty `13512` wrapped `K10BN8038947` + stripped `Bi Fuel kit (CNG/LPG)` header + Petrol trim fallback (`Petrol`).
- **Shriram CV, USGI & Go Digit `13361`:** Added Shriram `BAJAJ AUTO` 3W PCV inline row (`13569`, `13655`) + optional hyphen on `GJ - 13 - AW 4SPCR11PSY648551 &` (`13574`), USGI 3-line wrapped `G4FLLV098131`/`MZBEU812TLN184808` (`13580`), and Go Digit `13361` 17th VIN digit `6` (`MBHCZCB3SMM924886`).
- **Verification:** Kept honest PDF truth on `13498` (`--`) and `13574` (`2017`). Live `extract_all()` **83/83 checks (0 failures)** across Waves 1–3, `test_accuracy.py` (14/14), and `test_system.py` (12/12) passed.

## 2026-12-29 (33) — Wave 2 Surgical Fixes (`extract_policy_v2.py`, Pushed to `origin main`)
- **Bajaj:** Rejected `CAST`/`DISC`/`DRUM`/`BRAKE` in `tbl_mot`/`tbl` + row recovery (`13312` → `HERO HONDA`); removed Bajaj `Motor - PA` `od = net` override (`13322` → `od=''`); moved 3-zero IDV row match near top of `get_idv()` (`13422` → `37818`, before Taxi Benefits Rs. 1500); added CV engine/chassis row match (`13443` → `4SPCR11FPY627266`).
- **Go Digit, ICICI & Liberty:** Added watermark-tolerant Go Digit engine match (`13377`, `13378`) + wrapped chassis (`13361`); detected `OLA`/`CHETAK`/`ATHER`/`IQUBE` EVs as `Electric` + `Vehicle Registration Date` `mfg_year` for ICICI (`13413`, `13424`); checked Liberty `entitled for No Claim Bonus on Renewal ? o Yes þ No` (`13439` → `0`).
- **Tata AIG & Universal Sompo:** Allowed `-` in Tata AIG engine regex (`13332` → `46354451-4272795`) and added Universal Sompo CV wrapped table engine match (`13433` → `122L63918438`). Kept PDF truth `Diesel` on `13375` & `13333` (both PDFs explicitly print Diesel).
- **Verification:** Live `extract_all()` **50/50 checks (0 failures)** across Wave 2 + Wave 1, `test_accuracy.py` (14/14), and `test_system.py` (12/12) passed.

## 2026-12-29 (32) — Wave 1 Final 9-UID Fixes (Phases 1–2, Pushed to `origin main`)
- **Phase 1 (`e0a9f6b`, `extract_policy_v2.py`):** Added Kotak Motor summary-box engine/chassis parser (`13112`, `13138`, `13295`, `13299`), changed Bajaj 2W `m_bj_wrap` to non-greedy `{0,2}?` + pre-return guard (`13184` → `ACTIVA` / `SCOOTER`), clipped Tata AIG 2W `Hypothecation NA` bleed (`13248` → `SPLENDOR`), and allowed 1 intervening line in Chola CV `m_ch_ag` (`13251` → `PATEL AESHA GIRISHKUMAR`).
- **Phase 2 (`extract_policy_v2.py`):** Fixed Shriram CV wrapped 2-line vehicle table for `ATUL SHAKTI PICKUP BS 6` (`13122`), `ATUL SHAKTI 435` (`13169`), trailing `mfg_year` (`2018`, `2025`), and added `m_sr_eng` in `get_engine_chassis()` (`S8K8914787`, `24268`).
- **Verification:** Live `extract_all()` **9/9 real PDFs (0 failures)**, `test_accuracy.py` (14/14), and `test_system.py` (12/12) passed. Ready for Wave 2.

## 2026-12-29 (31) — Wave 1 Micro-Patch: Final 4 Regex Fixes (`extract_policy_v2.py`, Pushed to `origin main`)
- **Oriental Health `13220`:** Made colon optional after `Insured Name` (`:?[ \t]+`) so `clean_horizontal_text()` matches `PATEL PRADIP G.`.
- **Tata AIG Health `13188`:** Allowed `(?:[^\n]*\n){0,2}` wrapped header lines in both `m_ta_h_tbl` Net/Gross patterns (`24649`/`24649`).
- **Go Digit 2W SA TP `13221`:** Allowed optional 1–3 letter watermark token between `Net` and `Premium` (`Net TU Premium`), added `IA\d+` invoice-row fallback for Net (`1014`) & Gross (`1197`), and ensured standalone TP matches `tp = net`.
- **SBI CV `13127` / `13180`:** Switched `&` engine/chassis matcher from `re.search()` to `re.finditer()` so earlier prose (`MAHINDRA & MAHINDRA`, `TERMS & CONDITIONS`) is skipped.
- **Verification:** `py_compile`, 4/4 verbatim inline assertions, `test_accuracy.py` (14/14), and `test_system.py` (12/12) passed.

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
