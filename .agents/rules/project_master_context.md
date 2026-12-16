# Insurance Extractor — Master Project Context & Continuity Rule

1. **Read Master Context First:** At the start of any new conversation or when context from previous chats is needed, read `PROJECT_BLUEPRINT_AND_HISTORY.md` in the active workspace (`/mnt/data1/Coding/insurance_extractor_v4_beta/PROJECT_BLUEPRINT_AND_HISTORY.md` or `/mnt/data1/Coding/insurance_extractor_v2/PROJECT_BLUEPRINT_AND_HISTORY.md`) first to get the complete architecture, business rules, portal mappings, and chronological history.
2. **Keep Master File Updated:** Whenever significant features, bug fixes, rules, or workflow changes are completed (or when the user asks to save context), append a concise dated entry to **Section 5 (Complete Chronological Conversation Log)** and update **Section 6 (Current State, Active Rules & Next Steps)** of `PROJECT_BLUEPRINT_AND_HISTORY.md` so any future AI session has 100% up-to-date context without relying on chat history.
3. **Core Non-Negotiables:**
   - **100% Accuracy First:** Never guess or silently overwrite uncertain financial/policy fields; prefer Hold/Guardrails over wrong automation.
   - **Never Corrupt Live Excel Data:** All automated tests must run against isolated temporary files, never modifying `data/NOV 26 INWARD SHEET (3) (6).xlsx` or `data/AUTO_INWARD_SHEET.xlsx`.
   - **Verify After Edits:** Run `test_system.py` and `test_accuracy.py` using `./venv/bin/python` after backend/extractor changes.
