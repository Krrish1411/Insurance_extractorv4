# Architectural & Business Decisions Log

- **Python + Flask (`app.py`, port `5052`):** Lightweight local server that runs Python PDF/OCR/Excel libraries cleanly on an 8 GB RAM CachyOS PC.
- **Vanilla HTML/CSS/JS Workstation (`templates/`, `static/`):** Zero npm/webpack build step so edits apply instantly with no extra RAM overhead.
- **Chrome MV3 Extension (`extension/`):** Direct integration inside Gmail and `mineinsu.com` without needing paid Gmail API keys or Playwright browser overhead.
- **Dual-Side PDF Extraction (`pdfplumber` + `pypdfium2` + `pdftotext` + `Pillow`/`tesseract`):** Combines column-aware layout parsing for clean PDFs with rotated image OCR specifically for cheque photos.
- **Modular Blueprint Split (`routes/`, `core/`, `core/insurers/`):** Keeps files small (`<450` lines mostly) while preserving compatibility shims at root so existing scripts/tests never break.
- **Read-Only Gmail Print View Audit (`extension/gmail/audit.js`):** Fetches `/?ui=2&view=pt` with local caching so bulk Unique-ID checks run fast and never mark unread emails as read.
- **MAIN-World Chrome Scripting (`MAIN_WORLD_CLICK`, `MAIN_WORLD_SET_DATE`):** Bypasses `mineinsu.com` CSP blocks on `javascript:__doPostBack` links and drives Flatpickr calendars natively.
- **Single Master Excel (`data/AUTO_INWARD_SHEET.xlsx`):** Updates rows in-place by Policy No/Unique ID while keeping `B → AL` manual copy and `Col F` VLOOKUP intact.
- **Agency Combined OD/TP Rule (`OD + TP == Net`):** Maps `Section 1-3 → TP` and `Section 4 + Add-On + Inspection → OD` to match the agency's official `mineinsu.com` + Excel accounting.
- **Private GitHub Repo Excluding Data (`.gitignore`):** Backs up only clean code + extension (~300 KB) while keeping client PDFs, Excel sheets, `sessions/`, `backups/`, and `data/` strictly local.
- **Auto-Commit & Push Rule (`AGENTS.md`):** Every verified code or memory update is committed with a descriptive message and pushed to `origin main` automatically.
