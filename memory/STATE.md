# Project State & Roadmap — Insurance Extractor Beta v4 Pro

> **Last Verified:** 2026-12-16
> **Live Port:** `http://localhost:5052`
> **Test Status:** `test_system.py` (11/11 PASS) & `test_accuracy.py` (12/12 PASS)
> **GitHub Backup:** Private repo `https://github.com/Krrish1411/Insurance_extractor-.git` (`main` branch, clean code + extension only)

---

## Active Roadmap

### Phase 1: Stability, Dec 2026 IRDAI Format Support & Daily Reliability (Current)
- ✅ Modular architecture (`app.py`, `routes/`, `core/`, `core/insurers/`, `static/js/`, `extension/gmail/audit.js`) — verified **0 diff across 180 cached PDFs**.
- ✅ Security & privacy locks (`127.0.0.1` bind, CORS allowlist + CSRF guard, Downloads path jail, offline fonts).
- ✅ Extension fixes (`chrome.storage.session` sleep resilience, bounded download IDs, live numeric `amountGuardMaxDiff` fix, Page 3 byte cleanup).
- ✅ Lightweight speed upgrades (1-pass `pdftotext -bbox-layout` cut 180-PDF run from `24.14s` → `21.19s` with **0 diffs**, `workbook_info` mtime cache, `core/session_db.py` SQLite WAL store, blob URL cleanup).
- ✅ Finalized agency rule (`OD + TP == Net` restored: `Section 1-3 → TP`, `Section 4 + Add-On + Inspection → OD`).
- ✅ Added Gmail single-attachment download fallback (`extension/gmail_content.js`).
- ✅ Full-screen 4-section grouped Workstation UI & polished Extension popup/dock (backup: `backups/before_UI_changes.tar.gz` + Git tag `before-UI-changes`).
- ✅ Classic/Pro layout split restored (old compact flat grid in **Classic**, 4-section grouped workspace in **Pro**) + live CO badge / Extraction Health sync + `SA TP` `IDV=0` & `TP == Net` validation fixes.
- ✅ Clean code + extension backed up to private GitHub repo.
- ⏳ **Pending Real PDFs:** Update insurer regexes in `extract_policy_v2.py` & `core/insurers/` once the user provides actual post-Dec 15, 2026 PDFs from **Tata AIG** (new 4-section layout + CIS pages), **Bajaj General** (`Section 4` left / `1-3` right), and **Go Digit**.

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
1. **Mail Cheque Fuzzy Keyword → Force `CHEQUE` (`mail_parser.py`):** Detect spelling variations (`cheque`, `cheq`, `chq`, `check`, `chque`, etc.) in mail subject/body and force `payment_mode = "CHEQUE"` reliably.
2. **Dynamic Switch PDF Fix (`routes/case_routes.py` + `static/js/`):** Fix switching to another PDF inside a case on Workstation so it actually switches, dynamically promotes that PDF as the main policy PDF (updating fields, `Open PDF`, and portal upload).
3. **Crash/Browser-Close Auto-Save & Restore (`session_manager.py` + `session_db.py` + `api.js`):** Persist every manual edit/selection immediately and auto-restore the full active session (with edits) if the browser closes or refreshes accidentally.
