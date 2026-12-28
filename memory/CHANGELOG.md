# Changelog — Insurance Extractor Beta v4 Pro

*(Keep only the latest 10 entries; newest at top.)*

## 2026-12-28 (8) — Hotfix: Exact Skip Tracker & Missing-Row Report (`/audit`)
- **Backend Skip Report (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Tracked `BLANK_UNIQUE_ID`, `NON_NUMERIC_UNIQUE_ID`, and `DUPLICATE_UNIQUE_ID` rows in `_load_excel_rows_minimal(..., return_skipped=True)` plus `out_of_range_count`, persisted `skipped_report.json`, added `record_download_skip()` + `POST /api/ai-audit/log-skip`, auto-cleared UIDs on successful retry in `register_audit_pdf()`, and exposed `skipped_report` in `get_run_status()`.
- **Extension & Dashboard (`extension/background.js`, `extension/mineinsu_content.js`, `templates/audit.html`, `static/js/audit_dashboard.js`):** Logged all 3 MineInsu audit skip paths via `AI_AUDIT_LOG_SKIP`, and added a collapsible XSS-safe Skipped / Missing Rows table with 1-click **Copy Skipped Download UIDs (for Retry)**.

## 2026-12-28 (7) — Hotfix: Cheque Amount Fallback & TP Conversion NCB Blank
- **Cheque Amount Excel Sync (`core/mis_builder.py`, `core/session_manager.py`, `static/js/card_renderer.js`, `static/js/workstation.js`):** Defaulted blank `chq_amount` to `total_pre` for `CHEQUE` rows (both backend Col Z and local preview), and called `syncFieldBackend(fileId, 'chq_amount', ...)` when switching `payment_mode` to `CHEQUE`.
- **TP NCB Blank (`core/mis_builder.py`, `core/session_manager.py`, `static/js/workstation.js`):** Cleared `ncb` and skipped `ncb_hint` backfill whenever `sub_product` is TP (`sa tp`, `liability`, `tp only`, or `\btp\b`), while keeping Motor/Commercial Package `NCB = "0"` intact.

## 2026-12-28 (6) — AI Audit Phase 3: 1-Click Dashboard, Live Fix Status & Pending Re-Extract
- **Dashboard Routes (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Added `GET /audit`, `GET /api/ai-audit/run/<run_id>/status`, `GET /api/ai-audit/run/<run_id>/batch-prompt/<batch_id>`, `POST /api/ai-audit/run/<run_id>/refresh-pending`, and `POST /api/ai-audit/run/<run_id>/export-fix-pack` (`extractor_fix_pack.json`).
- **Light-First Dashboard (`templates/audit.html`, `static/js/audit_dashboard.js`, `templates/index.html`):** Built zero-CDN Light/Dark dashboard with 3-step workflow strip, batch pills (1-click Copy Prompt & Refresh), 7-bucket fault filter chips (default `All Action Needed`), XSS-safe diff table with 1-click Open PDF/Gmail, deferred Fix-Pack bar, and header link from `index.html`.

## 2026-12-28 (5) — AI Audit Phase 2: Lightning Gmail Sync & 12-Policy Batch Packager
- **Gmail Sync (`extension/gmail/audit.js`, `extension/background.js`):** Captured `matchedUidMap` from read-only `view=pt` + cached/snippet UID hits (zero mail opens), fixed pre-existing `resultsEl`→`resEl` bug, and added **`⚡ Sync N Gmail Subjects to AI Audit (:5052)`** routed cleanly via background worker bridge.
- **Sync, Portal Upload & Batch Packager (`core/ai_audit_engine.py`, `routes/ai_audit_routes.py`):** Added `/api/ai-audit/gmail-sync` (`gmail_uid_index.json`), `/api/ai-audit/upload-portal-xls` (`portal_index.json`), `_compact_layout_text()` (pages 1–3, `5500` chars cap), and `/api/ai-audit/build-batches` (`batch_XX.json` + Fix-As-You-Go `batch_XX_prompt.md`, clamped `5–15`, default `12`, `only_pending` carry-forward).

## 2026-12-28 (4) — AI Audit Phase 1: Audit vs Benchmark UI Split & Safe UID Vault Downloader
- **Audit Engine (`core/ai_audit_engine.py`):** Added run manager, UID range/list queue builder (clamped batch size `12`/`15`), legacy benchmark cache fallback, and atomic manifest/config storage under gitignored `data/ai_audit/` and `~/Downloads/Entry/audit_vault/`.
- **Flask Blueprint (`routes/ai_audit_routes.py`, `app.py`):** Added `/api/ai-audit/runs`, `/api/ai-audit/queue`, `/api/ai-audit/ingest` (with `is_safe_ingest_path`), and inline `/api/ai-audit/pdf/<run_id>/<uid>`.
- **Extension Split (`extension/mineinsu_content.js`, `extension/background.js`):** Added 2-tab toggle separating **AI Audit Suite** (Run ID, Min/Max UID, optional UID list, 12/batch indicator, Download/Stop/Open `:5052/audit`) from **Regression Benchmark Lab** (preserved untouched), with isolated `auditRouteState` download routing.

## 2026-12-28 (3) — Phase 3: Comparator `.xls` Support & Dead Stub Cleanup
- **HTML `.xls` Support (`compare_excel/compare_excels.py`):** Added repo root to `sys.path`, imported `parse_html_xls` from `core.day_end_verifier`, extended `_find_two_excels()` to discover both `*.xlsx` and `*.xls`, and loaded `.xls` files into the same `(sname, headers, records)` shape while leaving `.xlsx` handling unchanged.
- **Dead Stubs Removed (`core/insurers/`):** Removed 5 unused placeholder files (`bajaj.py`, `godigit.py`, `hdfc_icici.py`, `tata_aig.py`, `others.py`) and `__init__.py` after confirming zero imports; updated `memory/PROJECT_MAP.md`.
- **Verification:** `PARSE_HTML_XLS_WIRED_OK`, `CORE_INSURERS_REMOVED_OK`, `XLS_SMOKE_TEST_OK`, `test_system.py` (11/11 PASS), `test_accuracy.py` (12/12 PASS), **`CACHED_PDFS_CHECKED=333 | DIFF_COUNT=0` (`ZERO_DIFF_GATE_PASSED`)**.

## 2026-12-28 (2) — Phase 2: Error-Logging Labels & Bare-Except Cleanup
- **Fixed Log Labels (`core/session_manager.py`):** Replaced 5 copy-pasted `"session_manager._restore_from_sqlite"` strings with accurate labels matching each enclosing method (`_persist_session_log.json`, `_persist_session_log.sqlite`, `_log_correction`, `clear_session`, `_generate_report_pdf`).
- **Extractor Safety (`extract_policy_v2.py`):** Wired `log_error("extract_policy_v2.extract_text", exc2, detail=...)` when the fallback `pdftotext` call fails, and replaced all 3 bare `except:` blocks with `except (ValueError, TypeError):`.

## 2026-12-28 — Phase 1: Privacy & PII Hygiene
- **Externalized Overrides (`extract_policy_v2.py`, gitignored `data/intermediary_overrides.json`):** Added cached `_load_intermediary_overrides()` helper and moved live Go Digit and Bajaj partner override rules out of tracked code into gitignored `data/intermediary_overrides.json` (100% identical local extraction).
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
