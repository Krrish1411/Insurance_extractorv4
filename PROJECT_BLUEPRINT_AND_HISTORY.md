# Insurance Extractor Pro — Project Blueprint, Workflow, Rules & Complete Conversation History

> **Last Updated:** 2026-12-03 09:42 IST  
> **Workspaces:**  
> - Stable Production (`v3 Pro`, port `5051`): `/mnt/data1/Coding/insurance_extractor_v2/`  
> - Active Development & Benchmark (`Beta v4 Pro`, port `5052`): `/mnt/data1/Coding/insurance_extractor_v4_beta/` (shares `venv` via symlink to `insurance_extractor_v2/venv`)

---

## 1. Project Identity, Mission & Core Goals

**Mission:** Automate daily General/Motor/Health/SME insurance inward data entry from Gmail $\rightarrow$ Policy PDF Extraction $\rightarrow$ Master Excel MIS $\rightarrow$ `mineinsu.com` portal submission $\rightarrow$ Unique ID capture $\rightarrow$ Gmail Reply-All reference.

**Non-Negotiable Core Principles:**
1. **100% Accuracy Comes First:** A single wrong number or field in Excel or `mineinsu.com` directly costs money. Minimal manual review or "Hold for confirmation" is always better than silent wrong automation.
2. **Never Corrupt Live Production Data:** All tests run against isolated temporary Excel/JSON directories; live workbooks (`NOV 26 INWARD SHEET (3) (6).xlsx`, `data/AUTO_INWARD_SHEET.xlsx`) and the original working `backups/v2_working_backup_20261127` stay protected.
3. **India-First Conventions:** Dates strictly use Day-Month-Year (`DD/MM/YYYY` in Extractor/Excel, `DD-MMM-YYYY` on `mineinsu.com` Flatpickr calendars); currency and commissionable rules follow exact Indian agency inward rules.
4. **Auto-Click vs. Hold Freedom:** Every critical Save / Next / Upload / Send button in both `mineinsu.com` and Gmail must be individually toggleable between **Direct Auto-Click** and **Hold for User Review**.

---

## 2. End-to-End Daily Operator Workflow Blueprint

```mermaid
flowchart TD
    G["1. Gmail Inbox\nAgent sends structured Subject + Policy/KYC Attachments"] --> EXT1["Click '⚡ Send + Download Folder'\nQueues Mail Subject/Body & Date -> localhost:5051\nDownloads into ~/Downloads/insurance_cases/<seq>_<DD-MM-YYYY>_<REG>_<TPA>/"]
    EXT1 --> UNPACK["2. Auto-Unpack & Smart Policy Selection\nUnzips bundle, eliminates _1/_2 duplicates\nRejects KYC/PAN/Aadhaar/Quote/Old Policies -> picks New Policy PDF only"]
    UNPACK --> EXTRACT["3. Extraction + Mail Fusion + Cross-Check\nExtracts PDF fields + applies safe learned aliases\nOverrides Fuel from Mail, separates NCB vs Discount, checks CO == COMM PRE\nFlags 4W Package/OD missing Discount or Add-on (1 combined question)"]
    EXTRACT --> CLIENT["4. mineinsu.com Step 1 — Client Master\nFills Insured Name + TPA Mobile/Email (3 fields)\nOptional Auto-Save & captures Group Code"]
    CLIENT --> P1["5. mineinsu.com Step 2 — Policy Page 1\nTypes Group Code digit-by-digit in MAIN world\nSelects Policy Type, Policy No, Agency, Company, BA Name (TPA)\nMaps 2W/4W Product, DD-MMM-YYYY Flatpickr Dates, OD/TP/Add-On/NCB/Discount"]
    P1 --> P2["6. mineinsu.com Step 3 — Policy Page 2\nSkips first IDV section, fills TOTAL IDV / SA* only\nMaps Honda 2W -> HONDA SCOOTER, selects Model/Fuel/Reg/Year/CC/Engine/Chassis"]
    P2 --> P3["7. mineinsu.com Step 4 — Page 3 Document Upload (Option A)\nSelects Policy radio -> attaches Policy PDF via DataTransfer -> clicks Upload -> waits green\nSelects Other Documents -> attaches remaining docs -> clicks Upload -> waits green"]
    P3 --> SAVE["8. Two-Stage Save & Unique ID Capture\nClicks SAVE -> waits strictly for List page -> clicks View Top/Last 50 Records\nCross-checks Policy No + Name + Expiry + Premium -> captures Unique ID"]
    SAVE --> DONE["9. Sync Master Excel + Gmail Reply All\nUpdates AUTO_INWARD_SHEET.xlsx + switches Helper to #2\nCopies B->AL TSV if manual Excel needed\nGmail '↩️ Insert Unique ID' pastes pure digits (e.g. 13001) via Reply All"]
```

---

## 3. Project Mind: Business Rules, Portal Mappings & Constraints

### A. Commissionable Premium (`CO` / `COMM PRE`) Rules
| Product / Sub-Product | Commissionable Premium (`COMM PRE`) |
|---|---|
| `Motor - 4w Package` | **OD** (or OD + Add-On / Net depending on insurer breakup) |
| `Motor - 2w Package` | **Total Net Premium** |
| `Motor - SA OD` (2W / 4W Standalone OD) | **Total Net Premium** |
| `Motor - SA TP` (2W / 4W Liability Only) | **Total Net Premium** |
| Commercial Vehicle (`CV`) / Passenger / Goods | **Total Net Premium** |
| `SME - Fire`, `SME - WC`, Marine | **Total Net Premium** |
| `Health` | **Total Net Premium** |

### B. Mail Subject & Body Parsing Rules
- Example Subject: `GJ18EF5637=TPA0018=FRESH=CO-9,634=Private CaR=OD=DIESEL=LIBERTY=95%=WITH ADDON/NCB=20%`
- **Tokens Parsed:** Reg No (`GJ...`), TPA Code (`TPA0002`–`TPA9999`), Policy Type (`Fresh`/`Renewal`/`Rollover`), `CO` (`1,190` / `CO-9,634` $\rightarrow$ `9634`), Fuel (`PETROL`/`DIESEL`/`DIESAL`/`CNG`/`ELECTRIC`), Wheeler (`TW`/`2W`/`4W`/`PVT CAR`), Cover (`OD`/`TP`), TW Type (`SCOOTER`/`BIKE`), Office Remark (`WITH ADDON` $\rightarrow$ `WITH ADD ON`, `WITHOUT ADDON` $\rightarrow$ `WITH OUT ADD ON`), `NCB=` (kept strictly separate from Discount!).
- **Discount Parsing:** Matches `85 DIS`, standalone `%` (`=95%=`), decimals (`87.5`), and **mail body phrases** like `"no idea about discount"`, `"no idea of discount"`, `"dis no idea"` $\rightarrow$ stores `NO IDEA` in Discount Column (`U`).
- **Fuel Priority:** Mail explicit Fuel (`DIESEL` / typo `DIESAL`) always **overrides** PDF extraction if PDF misread `Petrol`.
- **4W Package & 4W SA OD Mandatory Check:** Requires **both** Discount % (or `NO IDEA`) and `WITH ADD ON` / `WITH OUT ADD ON`. If one or both are missing, generates **one single combined question** (`"Please confirm Discount % and With Add-on or Without Add-on?"`) and displays **`❓ Ask Missing`** only on emails that actually need it.

### C. `mineinsu.com` Portal Automation Rules
- **ASP.NET Postbacks (`__doPostBack`):** Never run `.click()` from Chrome's isolated content script on `javascript:__doPostBack(...)` links (CSP blocks them). Execute via `chrome.scripting.executeScript({ world: "MAIN" })`, strictly excluding `#ins-mineinsu-panel`!
- **Flatpickr Date Inputs:** Set via real MAIN-world Flatpickr instance (`fp.setDate(portalStr, true)` + `Enter`), Indian DD-MMM-YYYY format everywhere (`Period From*` then wait then `Period To*`).
- **Client Name Autocomplete:** Type Group Code character-by-character in MAIN world; if dropdown doesn't appear, erase last character and re-type last character + trigger jQuery `.autocomplete("search")` and wait 2–3s; if still missing, fill all remaining Page 1 fields and alert user to pick Client Name manually.
- **2W / 4W Product Mapping:**
  - `2W` $\rightarrow$ Insurance Type: **`Motor - TW`** (`Two Wheeler Package` / `Two Wheeler - Only OD` / `Two Wheeler - Only TP`)
  - `4W` $\rightarrow$ Insurance Type: **`Motor - PVT`** (`Private Car Package` / `Pvt Car - OD Only` / `Pvt Car - TP Only`)
- **Page 2 Rules:** Skip the first `IDV DETAILS` block (`Vehicle Value`); fill **only `TOTAL IDV / SA*`**. If `2W` and Make is `HONDA`, select **`HONDA SCOOTER`**.
- **Agency Alias Normalization:** `KIRANPUVAR` / `KIRAN PUVAR` $\rightarrow$ `KIRAN GHANSHYAMSINHJI PUVAR` (plus prefix/suffix matching in `scoreOptionMatch`).
- **Page 3 Document Upload (Option A):** Select **`Policy`** radio $\rightarrow$ bind selected Policy PDF via `DataTransfer` $\rightarrow$ click ASP.NET `AjaxFileUpload` `.ajax__fileupload_uploadbutton` (`Upload`) $\rightarrow$ wait for `(pending)` to clear and turn green $\rightarrow$ switch to **`Other Documents`** $\rightarrow$ attach remaining files $\rightarrow$ click `Upload` $\rightarrow$ wait green $\rightarrow$ respect `autoSavePolicy` (`SAVE` vs Hold).
- **Top 50 Verification:** Never blindly grab row 1 (co-workers submit concurrently). Match Policy No + cross-check Expiry Date, Insured Name, Reg No, and Premium before saving Unique ID.

### D. Excel, File Hygiene & Learning Safety Rules
- **Single Master Excel:** `data/AUTO_INWARD_SHEET.xlsx` (one master file updated in-place by Policy No; configurable triggers: click/close, auto on capture, manual only; optional backups).
- **Manual Copy Format (`B → AL`):** Copies 37 columns starting at **Column B (`Unique ID`)**, `C` (`Month`), `D` (`Inward Date`), `E` (`Policy Type`), **leaves Column F (`SM NAME` VLOOKUP) blank**, followed by `G → AL`.
- **Single Canonical Attachment Copy & Shutdown Cleanup:** Gmail attachment folders (`Downloads/insurance_cases/<seq>_.../`) overwrite cleanly (`conflictAction: "overwrite"`, zero `_1`/`_2` copies); extension-ingested PDFs are read in-place without extra `sessions/` or `temp_uploads/` duplicates. On server exit (`SIGINT`/`SIGTERM`/`atexit`), runtime `insurance_cases/`, `sessions/`, and `temp_uploads/` are cleared.
- **Learning Engine Safety Guard:** Learns aliases only for `model`, `make`, `sub_product`, `insu_br`—**strictly never** when original extracted value is `"Pending"`, `"Blank"`, `"NA"`, or empty.

---

## 4. System Architecture & Module Map

| File / Path | Responsibility |
|---|---|
| [app.py](file:///home/krish/Downloads/insurance_extractor_v2/app.py) | Flask backend (`:5051`), PDF extraction APIs, extension ingestion/manifest/blob endpoints, Excel sync, shutdown cleanup |
| [extract_policy_v2.py](file:///home/krish/Downloads/insurance_extractor_v2/extract_policy_v2.py) | Multi-insurer PDF extraction engine (Go Digit, Zuno, ICICI, Tata AIG, Bajaj, Liberty, Chola, Kotak, SBI, etc.) + `build_mis_row` |
| [pdf_geometry.py](file:///home/krish/Downloads/insurance_extractor_v2/pdf_geometry.py) | Column-aware & table-cell spatial extraction (`pdfplumber`) preventing two-column bleed |
| [policy_selector.py](file:///home/krish/Downloads/insurance_extractor_v2/policy_selector.py) | Distinguishes actual issued Policy PDFs from KYC (`PAN`/`Aadhaar`/`RC`), Old policies, and Quotes |
| [mail_parser.py](file:///home/krish/Downloads/insurance_extractor_v2/mail_parser.py) | Parses Gmail subject + body (`TPA`, `CO`, `NCB`, `Discount`, `NO IDEA`, `Add-on`, `Fuel` incl. typos) and fuses with PDF fields |
| [comm_rules.py](file:///home/krish/Downloads/insurance_extractor_v2/comm_rules.py) | Deterministic Commissionable Premium (`COMM PRE`) rules by product & sub-product |
| [validator.py](file:///home/krish/Downloads/insurance_extractor_v2/validator.py) | Accuracy & cross-check engine (Red errors, Amber warnings, CO mismatch, 4W 1-mail missing query) |
| [agent_db.py](file:///home/krish/Downloads/insurance_extractor_v2/agent_db.py) | Loads 199+ TPA codes, SM names, agent mobiles, emails from `data/NOV 26 INWARD SHEET (3) (6).xlsx` |
| [session_manager.py](file:///home/krish/Downloads/insurance_extractor_v2/session_manager.py) | Session records, sequential `#1/#2` assignment, edit diff tracking, correction logging |
| [learning_engine.py](file:///home/krish/Downloads/insurance_extractor_v2/learning_engine.py) | Persistent safe alias rules (`data/learned_rules.json`) |
| [excel_writer.py](file:///home/krish/Downloads/insurance_extractor_v2/excel_writer.py) | Automated Excel updater preserving `VLOOKUP` & `SR. NO` formulas |
| [templates/index.html](file:///home/krish/Downloads/insurance_extractor_v2/templates/index.html) | Local Workstation UI (`B → AL` copy, Settings modal, Learned Rules manager, validation banners) |
| [extension/](file:///home/krish/Downloads/insurance_extractor_v2/extension/manifest.json) | Chrome/Helium MV3 extension (`background.js`, `gmail_content.js`, `mineinsu_content.js`, `popup.html`, `popup.js`) |
| [test_system.py](file:///home/krish/Downloads/insurance_extractor_v2/test_system.py) & [test_accuracy.py](file:///home/krish/Downloads/insurance_extractor_v2/test_accuracy.py) | 11 system + 11 accuracy automated regression suites |

---

## 5. Complete Chronological Conversation Log (Nov 27–28, 2026)

1. **Nov 27, 18:19 — Kickoff & Goal Setting:** User explained priority ("correctness at max; mistake costs money") and offered to walk through the complete workflow to automate/enhance v2.
2. **Nov 27, ~18:30 — Full Daily Workflow + `/plan`:** User described Gmail intake (TPA, Fresh/Renewal, CO, discount, addon, attachments), new Excel sheet (`data/NOV 26 INWARD SHEET (3) (6).xlsx`), `mineinsu.com` portal entry, and Unique ID reference reply.
3. **Nov 27, ~18:40 — COMM PRE Rules & Client Creation Flow:** User provided exact `COMM PRE` rules (4W Pkg=OD; 2W Pkg/SA OD/TP/CV/Fire/WC=Net), asked about Gmail without org API, and explained Client Master flow (Insured Name + TPA Mobile/Email $\rightarrow$ Group Code). We audited 8 real sample PDFs and spotted multi-column extraction bugs.
4. **Nov 27, 18:49 — Browser Extension + Helium Choice:** User chose Helium browser extension + download routing into named folders. Confirmed agency name = Excel Col `AL`, TPA BA dropdown search, Policy Type from mail, and View Top 50 capture.
5. **Nov 27, 18:55 — Exact Portal Menu Flow & Backup:** User clarified `Master Data → Client Master → Add New Client → Group Code → Transaction Data → Policy Purchase GI → Add New GI Policy`. Created permanent backup at `backups/v2_working_backup_20261127` + `.zip` and updated plan. Approved (`18:56`) and v3 baseline was built & verified.
6. **Nov 27, 19:28 — Offline Status Fix:** Extension showed "server offline" when empty; fixed `/api/health` & `/api/case/active` to return `200` cleanly.
7. **Nov 27, 19:45 — Gmail `.zip` Auto-Unpack & Policy-Only Selection:** User noted Gmail downloads ZIP bundles; built `_unpack_zip_safe` + `policy_selector.py` to ignore KYC/PAN/Aadhaar and extract only the actual Policy PDF.
8. **Nov 27, 22:00 & 22:37 — `1_`/`2_` Folder Numbers, Extraction Audit & Single Workstation Tab:** Added sequential prefixes (`1_`, `2_`), live single-tab Workstation reuse/auto-sync, and audited 265 real PDFs to prepare a 4-step accuracy roadmap.
9. **Nov 27, ~22:50 — Steps 1, 2, 4 Extraction + DD/MM/YYYY + Portal Dropdowns & 2W/4W Rules:** Implemented non-motor cleanup, multi-page Tata/Bajaj fixes, Indian DMY dates everywhere, clickable dropdown selection, 2W (`Motor - TW`) / 4W (`Motor - PVT`) mappings, and `HONDA SCOOTER` rule for Honda 2W.
10. **Nov 27, 23:07 — Step 3 Extraction + Recent Client Code + Progressive Company Search:** Fixed Tata AIG SA OD/Add-on, Go Digit `YOUR DETAILS`, Zuno TP/IDV; changed Client Code capture to pick most recent matching row; added progressive Company Name dropdown typing.
11. **Nov 27, 23:28 — Tata AIG NCB Bug & Period From Date:** Fixed Tata AIG grabbing `NCB in Previous Policy` (`50% → 45%`, `25% → 20%`) and fixed `Period From*`, `+ Add New Client`, `+ Add New GI Policy`, and Page 1 $\rightarrow$ Next $\rightarrow$ Page 2 flow.
12. **Nov 27, ~23:35 — `Extension` CSP Error (`__doPostBack`):** Diagnosed MV3 CSP block on `javascript:__doPostBack` links; built `MAIN_WORLD_CLICK` in `background.js`.
13. **Nov 27, 23:43 — Unique `#1/#2` Sequence + Auto-Advance:** Fixed global `[data-thread-id]` bug causing every email to get `#1`; scoped Gmail thread ID lookup and auto-advanced `#1 Completed → #2 Active`.
14. **Nov 27, 23:54 — Flatpickr Calendar Selection + Client Auto-Save Toggle:** Added `MAIN_WORLD_SET_DATE` for Flatpickr (`Period From*`/`To*` + `Enter`) and `Auto-Save Client & Fetch Group Code` setting.
15. **Nov 27, 23:59 — Pre-Reload Errors:** Added `safeSendMessage` guard for `Extension context invalidated` with clean refresh toast.
16. **Nov 28, 00:06 & 09:00 — Duplicate `#3/#4` Fix, Single Master Excel & Modern UI:** Deduplicated duplicate download triggers (`2 → 2`), replaced per-session Excels with configurable Single Master `data/AUTO_INWARD_SHEET.xlsx`, and upgraded Workstation + Extension popup to SaaS-style dark UI.
17. **Nov 28, 09:17 — Liberty 4W SA OD (`#3`) & Discount/NCB Separation:** Fixed `GJ18EF5637=...=95%=WITH ADDON/NCB=20%` (`95%`/`87.5` discounts separated cleanly from `NCB=`), `Private Car` product classification, Liberty premiums/IDV/Make/Model/Mfg Year/Intermediary.
18. **Nov 28, ~09:40 — Top 50 Auto-Click + Cross-Check + Client Retry + Page 2 Only TOTAL IDV:** Added multi-field Top 50 verification (Policy No, Expiry, Name, Reg, Premium), 5s clear/re-paste Client retry, Popup Policy PDF display, Page 2 skipping first IDV block, and Save button.
19. **Nov 28, 09:59 — Test Row Leak Cleanup (`99887766` / `POL-CASE-001`):** Removed leaked test row from live `AUTO_INWARD_SHEET.xlsx` and wrapped tests in `isolated_excel_env()`.
20. **Nov 28, 10:14 & ~10:30 — Pure `13001` Reply All + Roadmap + Body `NO IDEA` + 4W 1-Mail Rule + Learning Engine:** Made Gmail Reply-All strict per email and pure digits only; saved `UPCOMING_FEATURES.md`; added Old-vs-New policy expiry comparison, mail body `"dis no idea"`/`"no idea about discount"`, single combined 4W Missing query, and `learning_engine.py`.
21. **Nov 28, 10:53 & 10:55 — Option A Explanation & Implementation + Comprehensive Auto-Click vs. Hold Settings:** Implemented `/api/case/<id>/attachments-manifest` & `/attachment-file` blob attach (`DataTransfer`) + all 7 Auto-Click vs. Hold settings (`autoSaveClient`, `autoNextPage1`, `autoNextPage2`, `autoUploadPage3`, `autoSavePolicy`, `autoSendUidReply`, `autoSendMissingReply`).
22. **Nov 28, 11:15 — 9 Usability & Hygiene Fixes:** `❓ Ask Missing` only shown when needed; Mail Fuel override; Copy Excel **`B → AL`** (leaving VLOOKUP `F` blank); blocked Chrome/ZIP `_1`/`_2` duplicates; single in-place file storage; server shutdown cleanup of `insurance_cases/` + `sessions/`; digit-by-digit Client typing; Page 2 $\rightarrow$ Page 3 upload button; yellow $\rightarrow$ green wait.
23. **Nov 28, 11:47 & 12:02 — `=DIESAL=` Typo, Panel Self-Click Bug, Learning Engine Q&A:** Fixed `DIESAL` typo; excluded `#ins-mineinsu-panel` from `MAIN_WORLD_CLICK` & button finders; added last-character backspace+retype in MAIN world for Client autocomplete; confirmed Learning Engine strictly ignores `"Pending"`.
24. **Nov 28, 12:26 — Zuno 4W Package/TP, `KIRANPUVAR` Alias & `AjaxFileUpload` Screenshots:** Fixed Zuno TP + Package priority & ICICI fallback; mapped `KIRANPUVAR` $\rightarrow$ `KIRAN GHANSHYAMSINHJI PUVAR`; targeted ASP.NET `.ajax__fileupload_uploadbutton` + `(pending)` clear + floating autocomplete selection + guarded `AUTO_TOP50_CAPTURE` off Page 1.
25. **Nov 28, 14:00–14:20 — Quote vs. Policy (`_QUOTE_` vs `TPSCHEDULEHC`) & `Beta v4 Pro` Benchmark Plan:** Planned Go Digit Quote rejection, Two-Stage Safe `Save & Capture ID`, and isolated **`Beta v4 Pro` (`:5052`)** pipeline to benchmark & verify 100% accuracy on all 626 Excel policies (starting with Batch 1 Smart Format Sampler across all 109 Company×Sub-Product pairs).
26. **Nov 30, 10:30–11:20 — Linux Migration, Cumulative Dual Extraction & Phase-Wise Benchmark (`v4_beta`):**
    - Repointed `v4_beta/venv` symlink to `/mnt/data1/Coding/insurance_extractor_v2/venv` and updated `test_system.py` `Entry` path to `os.path.expanduser("~/Downloads/Entry")`.
    - Consolidated benchmark cache into a single folder `~/Downloads/Entry/insurance_benchmark_v4/` (matching Chrome's default `Entry` download folder).
    - Implemented **Cumulative Dual Extraction** (`pdftotext -bbox-layout` structured table cells in `pdf_geometry.py` + `pdftotext -layout` text in `extract_policy_v2.py`), fixing Bajaj Hospital Cash (`13031`, `13033`), Personal Guard (`12446`, `12837`), Travel (`12449`, `13030`), My Health Care (`12704`), CV TP (`12846`), and 2W SA OD (`12996` `HERO MOTOCORP`) — reaching **12/12 (100%)** on valid issued Bajaj PDFs.
    - Upgraded `benchmark_engine.py` & `mineinsu_content.js` to **Phase-Wise Sub-Product Batches** (Phase 1A–1G top daily sub-products sampling 3–5 PDFs oldest→newest per company, Phase 2A–2C Health/SME/CV, Phase 3A–3B Range/All) and normalized `AHMEDABD`↔`AHMEDABAD` + `Indvidual`↔`Individual`.
27. **Nov 30, 11:24–12:02 — Benchmark CSP Fix & Gmail `All Unread` / `Send Checked` Automation:**
    - Fixed `MAIN_WORLD_CLICK` response check (`r?.result?.clicked`) in `mineinsu_content.js` so benchmark downloads never fall back to isolated `dlEl.click()` CSP blocks.
    - Upgraded `gmail_content.js`: `waitForAndTriggerGmailDownloads` polls up to 12s for virus-scanned attachments; `clickGmailBackToList` dispatches mousedown/mouseup/click + hash fallback; `All Unread` & `Send Checked` process **bottom-to-top** across the full page, auto-mark each downloaded email **Unread** as a visual cue (`Shift+U` fallback), and skip only active-session duplicates (`GET_SESSION_CASES`). Fixed `Send Checked (1)` double-count bug (`tr.zA.x7` vs checkbox).
28. **Nov 30, 14:05–14:12 — `v4_beta` & `v2` UI Cleanup, `Batch IDs`, `Ask Missing`, `SME-WC` & `NO IDEA`:**
    - Removed `Import ZIP`, global `Default Policy`/`Global TPA` bar, `Portal Active`, duplicate `Copy Row (B → AL)`, and `Sub-Product` header pill from `templates/index.html`; made `MAIL SUBJECT` full-width; removed popup folder path, `Sync`, and bottom copy chips from `mineinsu_content.js`.
    - Added `/api/case/<file_id>/clear-missing` + `CLEAR_MISSING_QUERY` so `❓ Ask Missing` clears the warning; fixed `Batch IDs` multi-mail navigation; added `SME - Wc` → `WC / Workman compensation insurance` and `NO IDEA` Discount fallback (`"0"` on numeric inputs).
29. **Nov 30, 17:00–17:42 — Dead Code Strip, Focus Mode, Persistent Timestamped Sessions & Cheque Photo OCR (`v4_beta`):**
    - Stripped `/session/import-zip` and `/api/batch-settings` from `app.py`/`session_manager.py`; added **End-of-Day Reconciliation** to `UPCOMING_FEATURES.md`.
    - Upgraded `session_manager.py` to create persistent timestamped folders `sessions/YYYY-MM-DD_HH-MM-SS_<id>/` with continuous `session_log.json` audit trails (preserved on shutdown by `cleanup_runtime_cases`).
    - Added **🎯 Focus 1 Policy** vs **📜 Scroll All** view toggle + `◀ Prev` / `Next Pending ▶` in `templates/index.html`.
    - Added configurable **🛡️ Pre-Save Amount Guard** (`amountGuardEnabled` + `Max ₹`) in `mineinsu_content.js`.
    - Built `cheque_detector.py` (Layer 1 filename/mail + Layer 2 background `tesseract` OCR gated by hard switch `auto_detect_cheque_ocr` in Settings, plus inline cheque image preview) and installed `pillow` + `pytesseract` in `venv` (`tesseract` installed on CachyOS).
    - Added Gmail sub-mail `Expand all` + `mail_message_count` → highlighted **Auto-Note** (`Check Mail: N mails found`) + **Personal Note** (`POST /api/case/<file_id>/note`) in `templates/index.html`.
    - Fixed Health `➕ Add Member` in `templates/index.html` (`policiesState` → `policies` in both `v4_beta` & `v2`) and `mineinsu.com` Page 2 Health member row matcher.
30. **Nov 30, 18:15–19:12 — Health Page 2 Timing, Real Mouse `SAVE`, Page 1 Safeguards & Session Recovery:**
    - Updated Health Page 2 to add all members → wait `1000ms` → fill `TOTAL IDV / SA*`; added `Health Insurance` / `Travel Insurance` + `Family Individual` / `Family Floater` auto-selection and amber `Product Name` highlight when unselected.
    - Added `"debugger"` permission + `TRUSTED_CLICK` in `background.js` for real hardware mouse clicks (`isTrusted: true`) on Page 3's left-side `SAVE` button (`findPolicyFinalSaveButton` scoped below Document Upload).
    - Added **Page 1 Mandatory-Field Safeguard**, **Smart Post-Capture Routing** (`2. Page 1` when `Group Code` exists, `1. Client` otherwise), and **`🚀 Auto-Start Next Policy if Group Code Exists`**.
    - Recovered all 16 policies (`13067`–`13082`) from `sessions/2026-11-30_17-52-30_dff2dcc1/session_log.json` into `recovered_B_to_AL.tsv` with all 95 audit events & manual edits intact.
31. **2026-12-02 – 2026-12-03 — 2W Benchmark 100% (41/41 Non-Scanned), Extension Guards, Cheque Rotation OCR & Excel Compare Tool:**
    - Upgraded `benchmark_engine.py`, `agent_db.py`, and `mineinsu_content.js` to final `NOV 26 INWARD SHEET (1) (1).xlsx` (694 rows, UIDs `12388`–`13114`).
    - Fixed 2W extraction across ICICI SA TP, Go Digit SA TP/OD, `MRS.` prefix stripping, `get_tw_type` word-boundary check, ICICI Total IDV, Tata SA OD (`od = net`), and `< 40`-char scanned PDF OCR fallback + warning (`19/43 → 41/43`, **41/41 = 100% non-scanned**).
    - Moved `HERO HONDA` (plain `PASSION` only) vs `HERO MOTOCORP` rule to `mineinsu_content.js`; blocked `"NO IDEA"` Discount pasting; tightened Make/Model matching (`minScore = 70`); added unified `-Select-` Page 1 + Page 2 Mandatory Lock Guards.
    - Fixed `cheque_detector.py` for rotated/portrait phone cheque photos (`90°/270°/0°` + `exif_transpose` + `Central Bank of India` OCR match).
    - Fixed `app.py` `insurance_cases_v4` auto-cleanup on End Session (`/api/purge-temp`) & shutdown (checking both `~/Downloads/insurance_cases_v4` and `~/Downloads/Entry/insurance_cases_v4`).
    - Built `compare_excel/` (`compare_excels.py`, `run_compare.sh`, `README.md`) for `.xlsx` vs `.xlsx` diff reports.
    - Analyzed MineInsu `PutUpRegister.xls` (763 portal entries, 18 companies, 56 Type/Product combos, 36 Makes) and planned 1-time DevTools dropdown export + user-reviewed Make/Model & Sub-Product portal mapping.

---

## 6. Current State, Active Rules & Next Steps
- **Master Context Rule:** `.agents/rules/project_master_context.md` instructs every future AI session to read this file for full context and update Section 5 + relevant rules after major changes.
- **Active Development:** `/mnt/data1/Coding/insurance_extractor_v4_beta/` (`:5052`) — `test_system.py` (11/11) and `test_accuracy.py` (12/12) passing.
- **Pending Features:**
  - Upgrade `compare_excel/compare_excels.py` to also compare MineInsu `PutUpRegister.xls` (HTML `.xls` export) directly against Master `.xlsx` (`NOV/DEC INWARD SHEET.xlsx`).
  - **Gmail Client/Unique ID Reply Audit:** Verify no processed mail was missed when replying with MineInsu Unique ID / Client ID.
  - **UPCOMING_FEATURES.md** items (Live Master Excel Viewer, End-of-Day Reconciliation Check, Hands-Free Autopilot Queue).
- **Next Targets:**
  1. Export live MineInsu Page 1 (`Insurance Type → Sub-Type → Product`, `Company`, `BA Name`) and Page 2 (`Make → Model` for 2W, 4W, CV) via 1-time DevTools Console script, then present a review report to the user **before** adding portal-only Make/Model & Sub-Product mapping rules.
  2. Run **Phase 1A, 1E–1G** & **Phase 2A–2C** benchmarks on `v4_beta` (`:5052`).
  3. Once `v4_beta` reaches 100% across Phase 1 & 2, sync all proven `v4_beta` upgrades cleanly into `v2` (`:5051`).
