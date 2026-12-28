# Project State & Roadmap — Insurance Extractor Beta v4 Pro

> **Last Verified:** 2026-12-28
> **Live Port:** `http://localhost:5052`
> **Test Status:** `test_system.py` (11/11 PASS) & `test_accuracy.py` (12/12 PASS)
> **GitHub Backup:** Private repo `https://github.com/Krrish1411/Insurance_extractor-.git` (`main` branch, clean code + extension only)

---

## Active Roadmap

### Phase 1: Stability, Dec 2026 IRDAI Format Support & Daily Reliability (Current)
- ✅ Modular architecture (`app.py`, `routes/`, `core/`, `static/js/`, `extension/gmail/audit.js`) — verified **0 diff across 180 cached PDFs**.
- ✅ Security & privacy locks (`127.0.0.1` bind, CORS allowlist + CSRF guard, Downloads path jail, offline fonts).
- ✅ Extension fixes (`chrome.storage.session` sleep resilience, bounded download IDs, live numeric `amountGuardMaxDiff` fix, Page 3 byte cleanup).
- ✅ Lightweight speed upgrades (1-pass `pdftotext -bbox-layout` cut 180-PDF run from `24.14s` → `21.19s` with **0 diffs**, `workbook_info` mtime cache, `core/session_db.py` SQLite WAL store, blob URL cleanup).
- ✅ Finalized agency rule (`OD + TP == Net` restored: `Section 1-3 → TP`, `Section 4 + Add-On + Inspection → OD`).
- ✅ Added Gmail single-attachment download fallback (`extension/gmail_content.js`).
- ✅ Full-screen 4-section grouped Workstation UI & polished Extension popup/dock (backup: `backups/before_UI_changes.tar.gz` + Git tag `before-UI-changes`).
- ✅ Classic/Pro layout split restored (old compact flat grid in **Classic**, 4-section grouped workspace in **Pro**) + live CO badge / Extraction Health sync + `SA TP` `IDV=0` & `TP == Net` validation fixes.
- ✅ Fuzzy mail cheque detection, PAN-card cheque false-positive guard, dynamic `switch-pdf` promotion, and SQLite WAL crash/browser-close auto-save & restore (`INS_TEST_MODE=1` isolated for tests).
- ✅ **Phase 1 Plan Complete:** `DEC 26 SHEET (1).xlsx` merged cleanly (`core/agent_db.py` header-name detection for `SUB SM`, **215 unique TPA codes**), dynamic `N ENTRY` Travel extraction + grouped `<Client Name> = <Unique ID>` reply, Gmail `"Press / for Help me write"` placeholder strip (`getRealComposeText`), and `chq`/`=CHQ=`/`chqno` matching.
- ✅ **Phase 2 Audit Safety Complete:** `core/error_logger.py`, atomic `.tmp.xlsx` + `os.replace()` save in `core/excel_writer.py`, `_detect_gst_multiplier()` + wider OCR fallback in `extract_policy_v2.py`, and XSS escaping in `extension/gmail/audit.js`.
- ✅ **Phase 3 Cleanup Complete:** Removed unused `templates/studio.html` + `/studio` route + `✨ Studio` link; updated stale `:5051` refs to `:5052`.
- ✅ **Phase 4 Foundation Complete:** Added `core/day_end_verifier.py` (stdlib HTML `.xls` parser + 5-bucket reconciliation).
- ✅ **Phase 5 Queue Ready:** Generated `data/dec15_benchmark_queue.json` (**140 Dec 15+ items**, skipped Row 391 — duplicate/invalid entry). Ready to download real post-Dec 15 PDFs for dual-format parser updates.
- ✅ **Privacy & PII Hygiene (Phase 1 Cleanup):** Externalized Go Digit & Bajaj partner overrides to gitignored `data/intermediary_overrides.json`, scrubbed real names/phones/emails/policy IDs from code, tests, and memory files (local commit `f95dded`).
- ✅ **Error-Logging & Bare-Except Cleanup (Phase 2 Cleanup):** Corrected 5 copy-pasted error log labels in `core/session_manager.py`, wired `log_error()` in `extract_policy_v2.extract_text()`, and replaced all 3 bare `except:` blocks with `except (ValueError, TypeError):` (local commit `2b9f7b8`).
- ✅ **Comparator `.xls` Support & Dead Stub Cleanup (Phase 3 Cleanup):** Added `parse_html_xls` `.xls` loading and discovery to `compare_excel/compare_excels.py`, removed unused `core/insurers/` placeholder stubs, verified **333/333 cached PDFs (`DIFF_COUNT=0`)**, and pushed all 3 cleanup commits to `origin main`.
- ✅ **AI Audit Phase 1 Complete (Local Commit `641da23`):** Added `core/ai_audit_engine.py`, `routes/ai_audit_routes.py` (`ai_audit_bp` registered in `app.py`), safe `audit_vault/<run_id>/<uid>/` routing in `extension/background.js`, and 2-tab UI (**AI Audit Suite** vs. **Regression Benchmark Lab**) in `extension/mineinsu_content.js`.
- ✅ **AI Audit Phase 2 Complete (Local Commit `8fd0ed6`):** Added read-only `matchedUidMap` + **`⚡ Sync Gmail Subjects to AI Audit (:5052)`** in `extension/gmail/audit.js` (also fixed `resultsEl`→`resEl`), `AI_AUDIT_GMAIL_SYNC` bridge in `extension/background.js`, `/api/ai-audit/gmail-sync`, `/api/ai-audit/upload-portal-xls`, `/api/ai-audit/build-batches`, `_compact_layout_text()` (page 1–3, 5500 chars), and Fix-As-You-Go 12-policy batch prompt packager.
- ✅ **AI Audit Phase 3 Complete:** Added `/audit`, `/status`, `/batch-prompt/<batch_id>`, `/refresh-pending`, and `/export-fix-pack` routes, Light-first `templates/audit.html` + `static/js/audit_dashboard.js` (Dark toggle, XSS-safe diff table, 1-click Copy Prompt / Open PDF / Open Gmail), linked `/audit` from `templates/index.html`, and pushed all 3 AI Audit phases to `origin main`.
- ✅ **Hotfix (Cheque Amount & TP NCB):** Defaulted blank `chq_amount` to `total_pre` in `core/mis_builder.py`, `core/session_manager.py`, `static/js/card_renderer.js` (backend sync on switch), and `static/js/workstation.js`; cleared `ncb` when converting Package/SA OD → TP (keeping Package `NCB = "0"` intact).
- ✅ **Hotfix (Skip Tracker & Missing-Row Report):** Added `skipped_report.json` (`excel_skipped` + `download_skipped`), `BLANK_UNIQUE_ID`/`NON_NUMERIC_UNIQUE_ID`/`DUPLICATE_UNIQUE_ID` tracking, `POST /api/ai-audit/log-skip`, auto-clear on successful retry, `AI_AUDIT_LOG_SKIP` extension logging, and collapsible Skipped Rows table with 1-click Copy Retry UIDs on `/audit`.
- ✅ **Upgrade (Per-Run Excel A-to-Z & Pending-Policy Skip Split):** Added `POST /api/ai-audit/upload-excel` (`audit_excel.xlsx`), `All UIDs in Audit Excel (A-to-Z)` default selector + `⚠️ Skip Report` button (`/audit#skipped-panel`) in MineInsu extension, split `NO_PDF_UPLOADED_PENDING_POLICY` vs `UID_ROW_NOT_FOUND_ON_PORTAL`, and excluded Pending No-PDF rows from retry copy list.
- ✅ **Upgrade (Dynamic AI Audit Suite & Reports):** Fixed recursive `setAuditCache()` bug and upgraded `extension/gmail/audit.js` for multi-entry Travel `NAME = UID` replies (rejecting `CO`/`IDV`/`NET`); added per-PDF fault isolation, stale batch cleanup, thread-safe async batch builder + live ETA progress bar, built-in Master Commander + Parallel Subagents prompt launcher, 5s Live Sync watcher, `insurer_summary`, and 1-click 5-sheet `.xlsx` + printable `.html` reports (local commit).
- ✅ **Surgical Non-Rule Pass Complete:** Wired `_file_lock` + PID/TID atomic save, `_detect_gst_multiplier()`, `log_error()`, hardened 3-Way Day-End Verifier UI (`/api/day-end-verify`), and `dec15_plus` Benchmark mode (**122/122 cached PDFs, `DIFF_COUNT=0`**).
- ✅ **Interconnectivity, Package IDV=0 Warning & Renewal Quote / Manual UID Complete:** Full category-switch cascade (`Age ↔ Discount`, `health_members` stash/hide, `portal_mapping` reset, `mail_parsed` backfill), Package `IDV=0` yellow warning, `📝 Quote Mode` (blank Excel Pol/Exp), and inline `Save UID` (1-step Master Excel + Gmail Batch/Insert sync).
- ✅ **Hotfix Phase 1 (Zero-Bug, Fuel Split & Schedule-Only NCB):** Preserved numeric `0` in `core/benchmark_engine.py`, initialized `portal_fuel_hint` + preserved `PETROL/CNG` bi-fuel tokens in `core/mail_parser.py`, and guarded commercial `Bonus Discount` + Tata AIG Schedule-only NCB (handling both bbox page dicts and string pages) in `extract_policy_v2.py` (commit `493db7d`).
- ✅ **Hotfix Phase 2 (Audit Rules, Calibrated Prompts & HTML Workbench):** Added permanent `memory/AUDIT_RULES.md`, wired it into `_render_batch_prompt_md()` and `get_commander_prompt_text()`, and upgraded `export_audit_report_html()` in `core/ai_audit_engine.py` with Gmail Subject + safe `Open Mail` link, 1-click Local PDF link, per-row 3-state `Pending / Fixed / Accepted` status + Operator Note textarea (`localStorage`), and Export/Import Notes JSON.
- ✅ **Extractor Upgrade Phase 01 (Wave A — Go Digit):** Fixed left-column insured `client_name` (blocks Agent/Partner Name leak), added `Year of Manufacture` for `mfg_year`, and broadened `Own Damage Premium ([`₹Rs.]*)` fallback in `extract_policy_v2.py` (commit `5c19bcf`, Push #1 after Phase 04).
- ✅ **Extractor Upgrade Phase 02 (Wave A — Tata AIG 2026 Redesign):** Added colon-separated `Make/Model/Variant:`, `Mfg Year:`, `CC/ KW:` lookups and swapped Section-I(A)/II(B)/IV(D) TP+OD premium mapping in `extract_policy_v2.py` (commit `cb60506`, Push #1 after Phase 04).
- ✅ **Extractor Upgrade Phase 03 (Wave A — Zuno `SmartDrive`):** Added `TOTAL SECTION I, II AND III PREMIUM` (TP) and `TOTAL PREMIUM (SECTION I + II + III + IV)` (Net) labels in `extract_policy_v2.py` (commit `151aaa7`).
- ✅ **Extractor Upgrade Phase 04 (Wave A Finale — Oriental & Chola):** Added Oriental `Policy No. :`, Cholamandalam `Policy/Certificate Number:`, and Oriental Health `Gross Premium :` in `extract_policy_v2.py` (commit `8381615`, **Push #1** live).
- ✅ **Extractor Upgrade Phase 05 (Wave B — `get_sum_insured()` & Bajaj WC/Marine):** Added Bajaj Marine (`Sum proposed for Insurance`), WC (`Total Declared wages`), and explicit labeled SI before hardcoded fallbacks, fixed `35,00,000`→`3500000` typo, and moved hardcoded list after `m_icici_si` (commit `30640a0`, Push #2 after Phase 07).
- ✅ **Extractor Upgrade Phase 06 (Wave B — Bajaj `GPG/PPG` & `Expiry` Anchor):** Mapped `Global Personal Guard` / `Premium Personal Guard` to `Health - PA - GPG / PPG` and added Bajaj schedule `Expiry Date` anchor stripping `previous`/`prev.`/`expiring` lines in `extract_policy_v2.py` (commit `5d1f391`).
- ✅ **Extractor Upgrade Phase 07 (Wave B Finale — ICICI `Motor - PA` & `Family Shield`):** Added CPA Owner-Driver → `Motor - PA` and fixed `4172/` / `Family Shield` to check `\bfloater\b|\bfamily\s+floater\b` (returning `Health - Indvidual` matching `constants.js` for Individual plans) in `extract_policy_v2.py` (commit `50ef97a`, **Push #2** live).
- ✅ **Extractor Upgrade Phase 08 (Wave C Finale — SBI NCB, Liberty Expiry & Scanned PDF Guard):** Checked SBI Page-1 `NCB (%)` before Page-4 `No Claim Bonus %`, added Liberty wrapped parenthesized `To ... (DD/MM/YYYY)` expiry, and added `is_scanned_pdf` (+ `needs_ocr`/`ocr_warning` on scanned early return) in `extract_policy_v2.py` (**Push #3** live — all 8 phases complete!).
- ✅ **P10.5 Phase 1 Complete (Local Commit `48cfd12` — Push held for Phase 3):** Fixed both P10 Phase 1 regressions (`13769` ICICI Elevate Family Floater & `13580` USGI `SELTOS`), USGI wrapped models (`13330` `CARENS`, `13680` `EXTER`) with 9+ char alphanumeric VIN/engine/chassis stripping, ICICI PA (`13353` `Health - PA - Accedent Suraksha` + split agency `JIGNESH KANTILAL PATEL`), ICICI Health 2-line agency (`13551`), and Go Digit SME blank-line Partner agency (`13587`, `13751`, `13744`). Verified 9/9 real PDFs, inline assertions, `test_accuracy.py` (12/12), and `test_system.py` (11/11).
- ✅ **P10.5 Phase 2 Complete (Local Commit `3492d74` — Push held for Phase 3):** Fixed USGI NCB (`13735` → `45`, `13330` OD-ratio → `25`), USGI CNG (`13735` `portal_fuel='Petrol+CNG'`), Bajaj 2W fuel/CC (`13113` word boundary on `m_trans` + safe 50–500 CC Petrol guard → `Petrol`/`109`), Chola CV spaced-date start/expiry (`13570` → `21/12/2026`–`20/12/2027`), ICICI Health start/expiry (`13769` → `25/12/2026`–`24/12/2027`, blocking Stamp Duty `04-Sep-2028`), and Health Age (`13551` → `44`, `13651` → `26`).
- ✅ **P10.5 Phase 3 Complete (All 3 P10.5 Phases Pushed to `origin main`):** Fixed Liberty wrapped reg/make/model (`13512` `GJ01HU4605` / `MARUTI` / `CELERIO`, `13465` `SWIFT`), Magma model & reg year (`13598` `CRETA` / `2022`), Bajaj 2W CC/Mfg (`13113` `109`/`2010`), Go Digit 2W models (`13103` `CT100`, `13470` `CB SHINE`), HDFC Ergo CC (`13126`), and Total IDV (`13514` Zuno `202986`, `13433` USGI CV `4220000`, `13459` Go Digit `631926`). Verified 43-file `py_compile`, all inline assertions, real vault PDFs, `test_accuracy.py` (12/12), and `test_system.py` (11/11).
- ✅ Clean code + extension backed up to private GitHub repo.
- ⏳ **Pending Real PDFs:** Update insurer regexes in `extract_policy_v2.py` once the user provides actual post-Dec 15, 2026 PDFs from **Tata AIG** (new 4-section layout + CIS pages), **Bajaj General** (`Section 4` left / `1-3` right), and **Go Digit**.

### Phase 2: Browser Verification & Portal Polish
- Verify Gmail single-attachment download live on real single-PDF emails after Chrome extension reload.
- Verify live `mineinsu.com` cheque entry, 1-member Health Individual switch, and `Portal Setup` searchable comboboxes during daily inward sessions.
- Run `compare_excel/compare_excels.py` (`PutUpRegister.xls` vs `AUTO_INWARD_SHEET.xlsx`) end-of-day audit when needed.

### Phase 3: Longer-Term Upgrades (Backlog from `UPCOMING_FEATURES.md`)
- End-of-day missing-UID / CO-mismatch reconciliation modal directly inside Workstation.
- Accurate MineInsu GST `myFunc()` live preview (₹2–4 rounding preview before opening portal).
- Studio UI (`/studio`) completion if user chooses to replace or merge Classic/Pro views.
- Optional Autopilot queue with human-in-the-loop safety pause gates.

---

## Exact Next 3 Tasks
1. **Reload Extension & Test Live Workflow:** Click Reload in `chrome://extensions`, restart Flask (`./venv/bin/python app.py`), and verify single-attachment Gmail download, cheque detection (with PAN card attached), `switch-pdf`, and browser-close auto-restore.
2. **Collect New Dec 15+ IRDAI PDFs (Tata AIG, Bajaj, Go Digit):** As soon as real new-format policy PDFs arrive in Gmail, inspect their exact `pdftotext` output (`Section I/II/III/IV` + CIS pages) and update extractor rules so `Section 1-3 → TP` and `Section 4 + Add-On + Inspection → OD`.
3. **Run Post-Regex Verification:** Whenever any new insurer regex is added, run `./venv/bin/python test_system.py` + `./venv/bin/python test_accuracy.py` + cached baseline check to ensure 0 regressions on existing 180+ formats.
