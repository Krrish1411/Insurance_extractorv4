# DO NOT BREAK — Critical Rules, Safety Guards & Working Features

> Any code change must preserve 100% of the rules and working features listed here.

## 1. Non-Negotiable Safety & Data Integrity Rules
1. **Never Touch Live Excel Files During Tests:** `test_system.py` and `test_accuracy.py` MUST always use temporary isolated directories — never overwrite `data/AUTO_INWARD_SHEET.xlsx` or `data/NOV 26 INWARD SHEET (1) (1).xlsx`.
2. **100% Accuracy Over Silent Guessing:** Prefer showing a warning / `"Pending"` / holding for user click over inventing or silently overwriting uncertain financial numbers, dates, or policy selections.
3. **Strict Client Privacy in Git:** `.gitignore` MUST always exclude `sessions/`, `data/`, `backups/`, `temp_uploads/`, `venv`, `*.xlsx`, `*.xls`, `*.pdf`, `.env`. Never commit client documents or passwords.
4. **Preserve Excel VLOOKUP & Sequence Columns (`mis_builder.py` & `excel_writer.py`):**
   - Copy `B → AL` leaves Column `F` (`SM NAME` VLOOKUP) blank.
   - `Engine No` & `Chassis No` are strictly excluded from Excel rows (portal Page 2 only).
   - Auto-Inward Excel inserts **1 blank separator row** between different closed sessions (`excel_session_state.json`).

---

## 2. Verified Business & Extraction Rules
1. **IRDAI Agency Premium Rule (Final — Dec 16, 2026):**
   - **TP (`TP` in Excel & `TP Premium` on `mineinsu.com`):** Sum of **Section 1 (Basic TP) + Section 2 (Legal Liability) + Section 3 (PA Cover)**. Do **not** split into `Other TP Premium`.
   - **OD (`OD` in Excel & `Basic/OD Premium` on `mineinsu.com`):** Sum of **Section 4 (Basic OD) + Add-On + Others / Inspection Charges**.
   - **Math Check (`validator.py`):** **`OD + TP == Net Premium`** (within configured rupee tolerance, default `₹2`) must hold and flag mismatch errors cleanly.
2. **Commissionable Premium (`COMM PRE`) Rules (`core/comm_rules.py`):**
   - `Motor - 4w Package` → **OD**
   - `Motor - 2w Package`, `SA OD`, `SA TP`, `Commercial (CV)`, `SME`, `Health` → **Net Premium**
3. **TP Policy IDV & Math Rule:** For `SA TP` / `Liability` / `TP Only` policies, **Excel Column `AG` (`IDV`) MUST be blank `""`**, **`mineinsu.com` Page 2 receives `"0"`**, `IDV = ""` or `0` must NOT trigger a warning (nor false yellow edit highlight), and **`TP == Net`** (`OD = 0`) is strictly enforced even when `Net == Mail CO`.
4. **Package NCB Zero Rule (`core/mis_builder.py`):** For Motor/Commercial **Package** policies, if NCB is blank, `"NO NCB"`, `"NIL"`, or `"NA"`, store `"0"` (never leave blank).
5. **All 2W Vehicles on `mineinsu.com`:** Always map to **`Two Wheeler Package` / `Two Wheeler - Only OD` / `Two Wheeler - Only TP`** — **never** select `Bike Package` / `Bike Liability`. Honda 2W maps to **`HONDA SCOOTER`**.
6. **Health Member & Product Rules:**
   - If only **1 insured member** remains, automatically switch to **`Individual` / `Family Individual`** (never force `Floater`), and **do not wipe** unrelated dropdowns when toggling Floater ↔ Individual.
   - Travel insurance (`Health - Travel`) uses proper Travel sub-options (`Floater` mis-scraped buckets filtered out).
   - Never auto-pick `newProdOpts[0]` blindly when the user did not select a product.
7. **Mail Fusion Priority:**
   - Explicit Fuel in mail (`PETROL`, `DIESEL`/`DIESAL`, `CNG`, `ELECTRIC`) **overrides** PDF extraction.
   - `NCB=` is kept strictly separate from `Discount %` (`85 DIS`, `=95%=`, `"no idea"` → `NO IDEA`).
   - `4W Package` & `4W SA OD` require both Discount % (or `NO IDEA`) and `WITH ADD ON` / `WITH OUT ADD ON`; if missing, build **1 combined question** (`missing_query`).
8. **Learning Engine Guard (`core/learning_engine.py`):** Never learn an alias rule when the original extracted value is empty, `"Pending"`, `"Blank"`, or `"NA"`.
9. **India-First Date Format:** Always `DD/MM/YYYY` in Extractor & Excel, and `DD-MMM-YYYY` in `mineinsu.com` Flatpickr calendars (Day first!).
10. **Cheque OCR & Mail Guard (`core/cheque_detector.py`, `core/mail_parser.py`):** Mail fuzzy cheque hints (`cheq`/`chq`/`by check`) force `payment_mode = "CHEQUE"` without blindly picking `img_files[0]` (PAN/RC); OCR scans 4 rotations prioritizing non-KYC images, rejects PAN/Aadhaar cards, and syncs live to Workstation even if card is focused.
11. **Crash-Safe Session Restore (`core/session_manager.py`, `core/session_db.py`, `static/js/workstation.js`):** Live edits auto-save via 450ms debounce + `pagehide` beacon to SQLite WAL (`data/workstation_state.db`) and auto-restore across browser/server restarts until `End Session` clears them. Tests MUST use `INS_TEST_MODE=1` isolated temp DBs.
12. **Category-Switch Interconnectivity (`core/session_manager.py`, `static/js/card_renderer.js`, `extension/mineinsu_content.js`):** Switching `prod`/`sub_product` (`Health ↔ Motor ↔ Commercial ↔ SME`) must swap `Age ↔ Discount`, hide/stash `health_members`, invalidate stale `portal_mapping`, backfill skipped `mail_parsed` hints, and check `f.prod === "Health"` strictly on Portal Page 2.
13. **Package `IDV = 0` Warning (`core/validator.py`):** Package/Bundled policies with explicit `IDV = 0` must show a yellow warning (`"Package policy has IDV = 0 — please verify IDV"`) without blocking save, while `SA TP` `IDV = 0` stays warning-free.
14. **Renewal Quote Mode & Manual UID (`core/mis_builder.py`, `core/excel_writer.py`, `routes/case_routes.py`, `static/js/card_renderer.js`):** `quote_blank_excel` keeps Excel `Col AJ` & `Col AK` blank while allowing temp Portal values; Manual `Save UID` upserts Master Excel (`row_num` → `Unique ID` → `Policy No`) with zero duplicate rows and immediately enables Gmail `Batch IDs` & `Insert Unique ID`.

---

## 3. Critical UI, Browser & Extension Guards
1. **Workstation Settings Persistence (`core/excel_writer.py` & `static/js/modals.js`):**
   - 3-Tab Settings modal (`Excel & Files`, `Automation & Accounts`, `Learned Rules`) persists `amount_tolerance_rs` (default `2`) and `gmail_account_index` across server restarts in `data/app_settings.json`.
   - In `extension/mineinsu_content.js`, numeric settings (`amountGuardMaxDiff`) must stay numbers — never coerce through `Boolean()`.
   - Modals (`Extra Msg`, `Custom Ask`, `Extraction Health`) must always close via `✕`, backdrop click, or `Esc`.
2. **Pro 3-Col / Classic Views (`static/js/workstation.js`):**
   - `Scroll All` and `🎯 Focus` must work reliably even with multiple manually uploaded PDFs.
   - `Open PDF` stays placed **before** `Open Mail`, and `Open Mail` respects `gmail_account_index`.
   - `PORTAL SETUP` uses modern dark searchable comboboxes (`static/js/portal_setup.js`).
   - `/api/portal-masters` loads cleanly from `BASE_DIR` (`routes/case_routes.py`).
3. **`mineinsu.com` ASP.NET Safety (`extension/background.js` & `mineinsu_content.js`):**
   - Always execute `javascript:__doPostBack(...)` clicks via `MAIN_WORLD_CLICK` (CSP blocks isolated-world click), and strictly exclude `#ins-mineinsu-panel`.
   - Flatpickr dates must use `MAIN_WORLD_SET_DATE`.
   - Client Master Save allows `N/A`, `NOT APPLICABLE`, or blank Mobile/Email without blocking.
   - Top 50 Records capture must cross-check Policy No + Expiry/Name/Premium (never blindly grab row 1).
4. **Gmail Safety (`extension/gmail_content.js` & `extension/gmail/audit.js`):**
   - `triggerGmailAttachmentDownloads` handles both `"Download all"` and **single-attachment fallback** (hover + click single download button).
   - Duplicate-reply guard prevents `Insert Unique ID` / `Batch IDs` from double-sending on already replied threads.
   - Unique-ID Audit modal MUST stay **100% Read-Only** (`/?ui=2&view=pt&search=all&th=...`) — never opens or marks unread emails as read, checks only user-sent replies for UIDs, and safely ignores `INWARD SHEET` / `ALREADY DONE` / amount numbers.
5. **Runtime Cleanup on Exit:** `app.py` (`SIGINT`/`SIGTERM`/`atexit`) cleans ephemeral runtime cases & `temp_uploads/` cleanly.
6. **Localhost Privacy & Security Guards (`app.py`, `routes/`, `templates/`):**
   - Flask binds strictly to `127.0.0.1:5052` (never `0.0.0.0`).
   - CORS allows only `http://127.0.0.1:5052`, `http://localhost:5052`, and `chrome-extension://*`; untrusted cross-origin / `cross-site` requests return `403`.
   - `/api/case/ingest-download` and `/api/benchmark/ingest` enforce `is_safe_ingest_path()` (`~/Downloads` / temp jail); `attachment-preview` enforces `os.path.realpath` inside `case_dir`.
   - `templates/index.html` & `studio.html` load zero external Google Fonts / CDNs.
7. **MV3 Service Worker & RAM Guards (`extension/background.js`, `mineinsu_content.js`, `static/js/api.js`):**
   - Routing state persists via `chrome.storage.session` across service worker sleep; `processedDownloadIds` is bounded to 200 entries.
   - `chrome.storage.onChanged` preserves numeric `amountGuardMaxDiff` (never coerces to `Boolean`).
   - Page 3 clears `meta.bytes` after creating `File`, and `syncSessionExcel(true)` revokes `URL.createObjectURL` blobs.
8. **1-Pass PDF & Cached Workbook Info:**
   - `extract_all()` runs `pdftotext -bbox-layout` first and falls back to `-layout` only when empty (**0 diffs on 180 cached PDFs**).
   - `excel_writer.get_workbook_info()` caches `(mtime, size) -> row_count` so polling never re-parses `.xlsx` unnecessarily.
