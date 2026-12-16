# Agent Rules — Insurance Extractor Beta v4 Pro

Follow these rules strictly on every task in this repository:

- **BEFORE ANY TASK:** Always read `@memory/PROJECT_MAP.md`, `@memory/DO_NOT_BREAK.md`, and `@memory/STATE.md` first.
- **BEFORE EDITING CODE:** Briefly list (3-5 bullets) which files you will edit and confirm nothing in `memory/DO_NOT_BREAK.md` will break.
- **AFTER EVERY CODE UPDATE (AUTOMATICALLY, WITHOUT BEING ASKED):** Update `memory/STATE.md`, add a top entry to `memory/CHANGELOG.md` (keep last 10), add new working features to `memory/DO_NOT_BREAK.md`, and update `memory/PROJECT_MAP.md` / `memory/DECISIONS.md` if structure or decisions changed.
- **VERIFICATION:** Run relevant syntax/unit checks (and `./venv/bin/python test_system.py` + `./venv/bin/python test_accuracy.py` for backend/extractor changes) against isolated test environments before reporting done.
- **GITHUB AUTO-PUSH:** After every verified code or memory update, ALWAYS stage clean tracked files (respecting `.gitignore`), commit with a clear descriptive commit message, and push to `origin main` (`https://github.com/Krrish1411/Insurance_extractor-.git`).
- **COMMUNICATION:** Explain changes in short, simple bullet points (no heavy jargon) with clickable file links. End every reply with: `"Memory synced: [list updated memory files]."`
