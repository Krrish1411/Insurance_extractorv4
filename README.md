# 🛡️ Insurance PDF Extractor v2 (Multi-PDF Workstation)

Self-contained PDF policy extraction and MIS inward workstation with pre-installed Virtual Environment (`venv/`). Aligned with Excel Inward Sheet (`NOV 26 INWARD SHEET.xlsx`).

---

## 🚀 How to Run

### Linux / macOS
```bash
./venv/bin/python app.py
```

### Windows
```cmd
venv\Scripts\python.exe app.py
```

Then open your web browser at:
`http://localhost:5052`

---

## ✨ Features Added in this Version

1. **Multi-PDF Uploads**:
   - Drag-and-drop or select multiple insurance policy PDFs at once.
   - Batch extraction with real-time status and individual policy cards.

2. **1-Click Excel Row Copy (Starting from Column E)**:
   - Slices from **Column E (`POLICY TYPE`)** to **Column AL (`AGENCY NAME`)**.
   - Preserves **Column F (`SM NAME`)** with the Excel formula `=VLOOKUP(G:G,'AGENT DETAILS'!C:D,2,0)`.
   - Secondary button `📋 Copy G → AL` if Column F is already pre-filled.

3. **1-Click All Rows Copy**:
   - Master `📋 1-Click Copy All Rows (E → AL)` button to copy all processed policies as a multi-line TSV.
   - Allows pasting 10–50 policies into Excel starting at cell E with a single `Ctrl + V`.

4. **TPA Code Paster & Agent Contact Auto-Fetcher**:
   - Auto-queries 200+ agents from the `AGENT DETAILS` sheet of `NOV 26 INWARD SHEET.xlsx`.
   - Displays Agent Name, SM Name, **Contact Number (with 1-click copy)**, and **Mail ID (with 1-click copy)**.
   - Global `⚡ Apply to All` button to set the TPA code across all uploaded policies in 1 click.

5. **Policy Type Selector**:
   - Defaults to **`Fresh`** (with instant toggles for `Renewal`, `Rollover`, `Portability`, `Endorsement`).
   - Global setting or per-card selector.

6. **Open PDF in New Browser Tab**:
   - `👁️ Open PDF (New Tab)` button on every policy card for quick native browser preview.

7. **Field-Level Edit & Reset System**:
   - Every field is directly editable.
   - Visual orange indicator for modified fields.
   - Individual `↺ Reset` button per field to restore original auto-extracted values.
   - `↺ Reset All` button to restore all fields for a policy card.

8. **New Excel Fields**:
   - **`TW Type` (Column R)**: `SCOOTER`, `BIKE`, `ELECTRIC` for 2-wheelers.
   - **`Age / Discount %` (Column U)**:
     - For Health policies: automatically selects the **MAX AGE** across all floater/family members.
     - For non-Health policies: ready for manual Discount % entry.
   - **`Office Remark` (Column AI)**: Quick options (`WITH ADD ON`, `WITH OUT ADD ON`, `REFERRED`, `PREFERRED`, `-`).
   - **`Insurance Branch` (Column J)**: Aligned to `AHMEDABD`.

9. **Database Server Engine & Chassis Copy**:
   - Placed at the very end of the fields list.
   - Individual 1-click copy buttons for `Engine No` and `Chassis No`.
   - **100% excluded from Excel row copy** (Excel row strictly stops at Column AL).

10. **Session Log & Archive Extractor (Manual On-Demand)**:
    - Automatically records in-session diffs of all manual corrections.
    - Click `📦 Download Session Archive (ZIP)` to generate a downloadable package containing:
      - `session_log.json` (machine-readable diffs for model training)
      - `session_report.html` (printable audit report)
      - All uploaded PDFs from that session.

---

## 📦 Package Contents

```
insurance_extractor_v2/
├── app.py                      # Flask Server & REST APIs
├── extract_policy_v2.py        # Core Extractor Engine (PDF text & regex parser)
├── agent_db.py                 # TPA Code & Agent Details DB (Excel reader & search)
├── session_manager.py          # Session Manager, Diff Tracker & ZIP Packager
├── NOV 26 INWARD SHEET.xlsx   # User's Master MIS & Agent Details Excel Workbook
├── templates/
│   └── index.html              # Multi-Policy Web UI
├── test_system.py              # Automated End-to-End Test Suite
├── requirements.txt            # Package Specifications
└── README.md                   # Documentation
```
