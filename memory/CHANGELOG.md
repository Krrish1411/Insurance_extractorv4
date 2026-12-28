# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-28 (2) — Phase 2: Error-Logging Labels & Bare-Except Cleanup
- **Fixed Log Labels (`core/session_manager.py`):** Replaced 5 copy-pasted `"session_manager._restore_from_sqlite"` strings with accurate labels matching each enclosing method (`_persist_session_log.json`, `_persist_session_log.sqlite`, `_log_correction`, `clear_session`, `_generate_report_pdf`).
- **Extractor Safety (`extract_policy_v2.py`):** Wired `log_error("extract_policy_v2.extract_text", exc2, detail=...)` when the fallback `pdftotext` call fails, and replaced all 3 bare `except:` blocks with `except (ValueError, TypeError):`.

## 2026-12-28 — Phase 1: Privacy & PII Hygiene
- **Externalized Overrides (`extract_policy_v2.py`, gitignored `data/intermediary_overrides.json`):** Added cached `_load_intermediary_overrides()` helper and moved live Go Digit (`1200098`) and Bajaj (`10103460`) partner override rules out of tracked code into gitignored `data/intermediary_overrides.json` (100% identical local extraction).
- **Scrubbed Hardcoded PII (`extract_policy_v2.py`, `test_system.py`, `test_accuracy.py`, `memory/STATE.md`, `memory/CHANGELOG.md`):** Replaced literal personal names/phones/emails/policy IDs in comments, tests, and memory logs with anonymized examples and dynamic `core.agent_db.agent_db.get_agent("TPA0134")` assertions.

## 2026-12-25 — Category-Switch Interconnectivity, Package IDV=0 Warning, Quote Mode & Manual UID
- **Category-Switch Interconnectivity (`core/session_manager.py`, `static/js/card_renderer.js`, `static/js/workstation.js`, `static/js/api.js`, `extension/mineinsu_content.js`):** Added `_align_category_fields()` + `refreshStructuralCardDom()` so switching `Health ↔ Motor ↔ Commercial ↔ SME` cleanly switches `Age (Max Age) ↔ Discount % (Manual)`, hides/stashes `health_members`, restores skipped `mail_parsed` hints (`discount`/`ncb`/`age`), clears stale `portal_mapping` & `od_tp_saod_conflict`, syncs `portal_fuel` & Package `NCB=0`, and locks Extension Page 2 Health detection strictly to `f.prod === "Health"`.
- **Package `IDV = 0` Warning (`core/validator.py`):** Added yellow warning (`"Package policy has IDV = 0 — please verify IDV"`) for Motor/CV/SME Package & Bundled policies when `IDV = 0`, while keeping blank Motor IDV as Error and `SA TP` `IDV = 0` clean.
- **Renewal Quote Mode & Manual Unique ID (`core/mis_builder.py`, `core/excel_writer.py`, `routes/case_routes.py`, `routes/excel_routes.py`, `static/js/card_renderer.js`, `static/js/api.js`):** Added `📝 Quote Mode` (keeps Excel `Col AJ` Expiry & `Col AK` Policy No blank while allowing temp Portal values) and inline `Manual UID...` + `Save UID` button on cards (auto-upserts Master Excel row via `row_num` → `Unique ID` → `Policy No` with zero duplicates, and immediately feeds Gmail `Batch IDs` & `Insert Unique ID`).
- **Verification:** `SYNTAX_OK`, `INTERCONNECTIVITY_QUOTE_UID_ALL_PASS`, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS), **`CACHED_PDFS_CHECKED=122 | DIFF_COUNT=0`**.

## 2026-12-22 — Surgical Non-Rule Fixes, Day-End Verifier UI & `dec15_plus` Benchmark
- **Excel Lock & Atomic Save (`core/excel_writer.py`):** Wrapped `append_or_update_case()`, `sync_cases()`, and `update_unique_id()` in `with self._file_lock:`, switched `_atomic_save()` to PID+TID unique temp filenames, and wired `log_error()`.
- **GST Multiplier & Error Logger (`extract_policy_v2.py`, `core/session_manager.py`):** Wired `_detect_gst_multiplier(text)` into `reconcile_premiums()` fallbacks (preserving Health & Zuno/Liberty guards) and wired `log_error()` into operational error handlers.
- **3-Way Day-End Verifier UI (`core/day_end_verifier.py`, `routes/excel_routes.py`, `templates/index.html`, `static/js/modals.js`, `extension/gmail/audit.js`):** Added 2-row banner skipping in `parse_html_xls()`, Unique ID-first join (excluding `Policy Type` from Policy No), Total/Net/OD/TP/Expiry Date diffs, `POST /api/day-end-verify` & `/api/day-end/gmail-audit`, Workstation modal, and Gmail `"Send Missing UIDs to Workstation"` button.
- **Dec 15+ Benchmark Runner (`core/benchmark_engine.py`, `routes/benchmark_routes.py`, `extension/mineinsu_content.js`):** Added `load_dec15_benchmark_queue()`, `find_ground_truth_by_uid()`, `mode="dec15_plus"`, and the `Phase 4: Dec 15+ New IRDAI Format (140 Rows)` dropdown option.
- **Verification:** `ALL_SYNTAX_OK`, `SURGICAL_UNIT_CHECKS_ALL_PASS`, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS), **`CACHED_PDFS_CHECKED=122 | DIFF_COUNT=0` (`ZERO_DIFF_GATE_PASSED`)**.

## 2026-12-19 (6) — Fix `msg with ID` & Accepted `CO` in Batch + Multi-Entry Replies
- **Batch IDs Reply Fix (`extension/gmail_content.js`):** Ensured `startBatchSendUniqueIds()` appends `uid_extra_msg` and accepted `CO = <actual>` for both single and grouped multi-entry (`N ENTRY` Travel) threads, matching single `Insert Unique ID`.

## 2026-12-19 (5) — Phase 5: Dec 15+ Benchmark Queue Generated
- **Benchmark Queue (`data/dec15_benchmark_queue.json`, gitignored):** Generated **140 clean post-Dec 15 items** from `DEC 26 SHEET (1).xlsx` (skipped Row 391 — duplicate/invalid entry): Bajaj 79, Tata AIG 19, Go Digit 12, Zuno 7, ICICI 4, Liberty 4.

## 2026-12-19 (4) — Phase 4: 3-Way Day-End Verifier Foundation
- **New Module (`core/day_end_verifier.py`):** Zero-dependency stdlib HTML `.xls` parser (`parse_html_xls`) for MineInsu `PutUpRegister.xls` exports + 5-bucket reconciliation (`matched`, `amount_mismatch`, `missing_in_portal`, `missing_in_excel`, `missing_uid_in_mail`).
- **Verification:** Verified with mock HTML `.xls` unit check (`DAY_END_VERIFIER_OK`).

## 2026-12-19 (3) — Phase 3: Cleanup (Removed Unused Studio UI & Stale :5051 Refs)
- **Removed Unused Studio UI (`templates/studio.html`, `routes/extract_routes.py`, `templates/index.html`):** Deleted the unused 1,004-line `studio.html` template, removed `/studio` route, and cleaned up the `✨ Studio` header link.
- **Docs Sync (`README.md`, `UPCOMING_FEATURES.md`):** Updated stale `:5051` port references to `:5052`.

## 2026-12-19 (2) — Phase 2: Audit Safety Fixes (Atomic Excel Save, Error Logger, GST/OCR & XSS Guard)
- **Error Logger (`core/error_logger.py`):** Added lightweight bounded local error logger (`data/error_log.txt`, auto-truncates at 512 KB, disabled in `INS_TEST_MODE=1`).
- **Atomic Excel Save (`core/excel_writer.py`):** Added `_file_lock` (`threading.Lock`) and `_atomic_save()` (`.tmp.xlsx` + `os.replace()`) so interrupted saves can never corrupt the master `.xlsx`.
- **Extractor Safety (`extract_policy_v2.py`):** Added `_detect_gst_multiplier()` (detects explicit 5% / 12% / 18% GST), widened OCR fallback trigger for tiny non-policy text (`max_pages=4`), and fixed stale TP IDV comment.
- **XSS Guard (`extension/gmail/audit.js`):** Escaped `dateStr`, `sender`, `subj`, `lastPreview`, `msgCount`, and enforced `http/https` href validation in the Unique ID Audit modal.

## 2026-12-19 — Phase 1: Gmail AI Hint Fix, Dynamic N-Entry Travel, CHQ Match & DEC 26 TPA Merge
- **DEC 26 TPA Merge (`core/agent_db.py`):** Added header-name column detection (handles `DEC 26` new `Col E = SUB SM` shifting Phone to `Col F` and Email to `Col G`), trims whitespace inside emails (`TPA0906`), deduplicates duplicate codes, and merges missing `NOV 26` codes as fallback (**215 total unique codes**).
- **Dynamic N-Entry Travel (`core/mail_parser.py`, `core/session_manager.py`, `routes/case_routes.py`, `extension/gmail_content.js`):** Added `TARVEL`/`TRAVL`/`TRVEL` typo tolerance, dynamic `N >= 2` entry extraction (`entry_count_hint`), multi-PDF registration sharing one Gmail thread, and grouped **1-reply-per-thread** `<Client Name> = <Unique ID>` replies in both single & batch Gmail modes.
- **Gmail AI Hint Fix (`extension/gmail_content.js`):** Added `getRealComposeText(box)` to strip Gmail's `"Press / for Help me write"` placeholder before pasting Unique IDs.
- **Fuzzy `chq` Match (`core/mail_parser.py`, `core/cheque_detector.py`):** Expanded cheque detection to match `chq`, `=CHQ=`, `chqno`, `chq\d`, and common typos.
- **Verification:** `py_compile`, `node --check`, `test_system.py` (11/11 PASS), `test_accuracy.py` (PASS, updated dynamic `row_num >= 2` assertion for DEC 26).

## 2026-12-17 — Fuzzy Mail Cheque, PAN Guard, Dynamic Switch-PDF & Crash-Safe Session Restore
- **Cheque Detection (`core/mail_parser.py`, `core/cheque_detector.py`, `routes/case_routes.py`, `static/js/api.js`):** Added fuzzy cheque keyword matching (`cheq`, `chq`, `chque`, `cheuqe`, `by check`) to force `payment_mode = "CHEQUE"`, stopped blindly returning `img_files[0]` (PAN card) as the cheque image, added PAN/Aadhaar OCR rejection + non-KYC image priority, kept background OCR running even after mail signal, and synced cheque state cleanly to live cards even while focused.
- **Dynamic Switch PDF (`routes/case_routes.py`, `static/js/card_renderer.js`, `static/js/api.js`):** Updated `_switch_record_to_pdf` to swap `other_documents`, refresh `portal_mapping`, re-run Layer 1 cheque detection, save session state, and reload Pro PDF viewer + metrics on switch.
- **Crash/Browser-Close Auto-Save (`core/session_db.py`, `core/session_manager.py`, `static/js/workstation.js`, `test_system.py`, `test_accuracy.py`):** Added `SessionManager.save_session()` + SQLite WAL startup auto-restore (`_restore_from_sqlite()`), 450ms debounced live field sync + `pagehide` beacon flush, and isolated `INS_TEST_MODE=1` temp DBs for tests.
- **Verification:** `py_compile`, `node --check`, `NEW_FIXES_UNIT_PASS`, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS).

## 2026-12-16 (7) — Batch Gmail Ingest Timeout Increase for Scanned PDFs
- **Gmail Batch Ingest (`extension/gmail_content.js`):** Increased `waitForNextIngest` timeout from `28s` to `65s` so scanned PDFs undergoing Tesseract OCR (`~16s+` per PDF) don't falsely time out and skip during batch download.

## 2026-12-16 (6) — Live CO Badge Sync, SA TP Rules & Classic/Pro Layout Split
- **Validation (`core/validator.py`):** Allowed `IDV = ""` or `0` on `SA TP` / `Liability` / `TP Only` policies without false warning (warns only if `IDV > 0`); added strict `TP == Net` (and `SA OD` `OD == Net`) error checks so `Net == CO` without `TP == Net` triggers a red error.
- **Classic vs Pro Layout (`static/js/card_renderer.js`, `static/css/workstation.css`):** Restored the compact flat `.card-fields-grid` in **Classic** mode and moved the 4-section grouped workspace (`ws-sections`) into **Pro** mode.
- **Live Sync (`static/js/card_renderer.js`, `static/js/workstation.js`, `static/js/api.js`, `static/js/modals.js`):** Fixed stale `Mail CO ≠ COMM PRE` badge in Section 3 header after editing/resetting fields or toggling `Accept CO Diff`, prevented false yellow highlight on untouched `SA TP` `IDV = 0`, and synced `Extraction Health` metrics live on every edit/reset.
- **Verification:** `py_compile`, `node --check`, `VALIDATOR_NEW_RULES_PASS`, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS).

## 2026-12-16 (5) — Extension 2-Column Pill Switch Grid & 5-Tab Horizontal Stepper
- **Extension Popup (`extension/popup.html`):** Replaced plain vertical checkboxes with a sleek 2-column grid of real pill toggle switches (blue ON / slate OFF).
- **Floating Dock (`extension/styles.css`, `extension/mineinsu_content.js`):** Fixed `.ins-step-tabs` from 4 columns to 5 columns with crisp labels (`Client | Page 1 | Page 2 | Docs | Top 50`) so all 5 steps sit on one horizontal row.

## 2026-12-16 (4) — Full-Screen 4-Section Workstation UI & Polished Extension Suite
- **Backup Created:** `backups/before_UI_changes.tar.gz` (local) + Git tag `before-UI-changes`.
- **Workstation UI (`static/css/workstation.css`, `static/js/card_renderer.js`):** Expanded to full-screen width (`100%`), grouped fields into 4 clean sections (`1. Identity & Insurer`, `2. Dates & Discounts`, `3. Premium Math` with `+`/`=` operators & mismatch highlight, `4. Vehicle Details` + Portal-only Engine/Chassis) with calm balanced dark-slate palette and zero duplicate summary strip.
- **Extension UI (`extension/popup.html`, `extension/styles.css`):** Tightened compact popup (`396px`) and `mineinsu.com` floating dock (`360px`) with crisp flat-slate surfaces and balanced accents (removed heavy blur/gradient overhead).

## 2026-12-16 (3) — Security Locks, MV3 Fixes & Lightweight Speed Pass (0-Diff Verified)
- **Privacy & Security (`app.py`, `core/runtime.py`, `routes/case_routes.py`, `routes/benchmark_routes.py`, `templates/`):** Bound Flask strictly to `127.0.0.1`, added strict CORS allowlist + cross-site `403` guard, added `is_safe_ingest_path()` Downloads jail + `realpath` check on attachment preview, and removed external Google Fonts links.
- **Extension Reliability (`extension/background.js`, `extension/mineinsu_content.js`):** Backed MV3 routing state with `chrome.storage.session`, bounded `processedDownloadIds` to 200, fixed live `onChanged` numeric bug for `amountGuardMaxDiff`, and freed `meta.bytes` after Page 3 `File` creation.
- **Lightweight Speed (`extract_policy_v2.py`, `core/excel_writer.py`, `core/session_db.py`, `static/js/api.js`):** Switched to 1-pass `pdftotext -bbox-layout` (180 PDFs: `24.14s → 21.19s`, **0 diffs**), added `(mtime, size)` cache for `get_workbook_info()`, added built-in SQLite WAL store (`core/session_db.py`), and revoked blob URLs on session close.
- **Verification:** `SECURITY_GUARDS_ALL_PASS`, `SQLITE_STORE_PASS`, `180/180` cached PDFs **0 diffs**, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS).

## 2026-12-16 (2) — Added Operator Daily Workflow Memory
- **New Memory Doc ([memory/WORKFLOW.md](file:///mnt/data1/Coding/insurance_extractor_v4_beta/memory/WORKFLOW.md)):** Documented operator role, input formats, and the full 5-part end-to-end daily workflow (Gmail → Workstation `:5052` → `mineinsu.com` → Master Excel → Gmail Reply/Audit).
- **Updated [memory/PROJECT_MAP.md](file:///mnt/data1/Coding/insurance_extractor_v4_beta/memory/PROJECT_MAP.md):** Listed all `memory/` docs explicitly in the project tree.

## 2026-12-16 — Agency OD/TP Rule, Gmail 1-Attachment Fix, GitHub Backup & Memory Setup
- **Gmail Single-Attachment Download (`extension/gmail_content.js`):** Added hover + single download icon fallback when `"Download all"` button is not present.
- **Agency Final IRDAI Premium Rule:** Confirmed with agency — `Section 1-3 → TP` and `Section 4 + Add-On + Inspection → OD`, keeping strict `OD + TP == Net` validation in `core/validator.py` (no separate `Other TP` split on `mineinsu.com`).
- **Private GitHub Backup:** Added `.gitignore` excluding `sessions/`, `data/`, `backups/`, `venv`, `*.xlsx`, `*.pdf` and pushed clean code + extension to `https://github.com/Krrish1411/Insurance_extractor-.git` (`main`).
- **AI Continuity Setup:** Performed full repo audit and created `AGENTS.md` + `memory/` (`PROJECT_MAP.md`, `DO_NOT_BREAK.md`, `STATE.md`, `DECISIONS.md`, `CHANGELOG.md`).
- **Verification:** `test_system.py` (11/11 PASS) and `test_accuracy.py` (12/12 PASS).

## 2026-12-14 — Cheque OCR Visibility, 1-Member Health Auto-Switch & Combobox UX
- **Cheque OCR (`core/cheque_detector.py`, `static/js/api.js`):** Upgraded 4-rotation preprocessing + IFSC bank detection + pincode filtering and synced cheque mode visibly into live Workstation UI.
- **Health & Travel Setup (`static/js/api.js`, `static/js/portal_setup.js`):** Fixed 1-member auto-switch to `Individual`/`Family Individual`, preserved existing dropdowns when toggling Floater↔Individual, filtered invalid `Floater` travel buckets, and upgraded `PORTAL SETUP` to modern dark searchable comboboxes.
- **Client Master Save (`extension/mineinsu_content.js`):** Allowed `N/A` / `NOT APPLICABLE` / blank Mobile & Email without blocking save.

- **Business & UI Fixes:** Restored TP `IDV = ""` in Excel (while `mineinsu.com` gets `0`), forced `Two Wheeler` product mapping for all 2W policies, set Package blank NCB to `"0"`, persisted 3-tab Settings across restarts, fixed global rupee tolerance in `mineinsu_content.js`, added `Open Mail` account index & blank separator rows between Excel sessions.
