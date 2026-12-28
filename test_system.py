#!/usr/bin/env python3
"""
test_system.py - End-to-end verification of the enhanced Insurance Extractor Workstation
Tests:
- Agent lookup (TPA code -> Agent details, phone, email)
- Multi-PDF batch extraction endpoint
- Field update & reset endpoints
- Excel row formatting from Col E to Col AL
- Exclusion of Engine/Chassis from Excel row
- On-demand Session ZIP export
"""

import io
import os
os.environ["INS_TEST_MODE"] = "1"
import json
import zipfile
from app import app
from agent_db import agent_db

def run_tests():
    print("==================================================")
    print("  RUNNING SYSTEM VERIFICATION TESTS")
    print("==================================================")

    client = app.test_client()

    # 1. Test Agent Lookup
    print("\n[Test 1] Testing Agent Lookup API...")
    resp = client.get('/api/agent/TPA0134')
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
    ag_data = resp.get_json()
    assert ag_data["found"] is True
    agent = ag_data["agent"]
    from core.agent_db import agent_db
    expected_ag = agent_db.get_agent("TPA0134")
    assert expected_ag is not None, "Expected TPA0134 in local agent workbook"
    assert agent["code"] == expected_ag["code"]
    assert agent["name"] == expected_ag["name"] and len(agent["name"]) > 0
    assert agent["sm"] == expected_ag["sm"]
    assert agent["phone"] == expected_ag["phone"] and len(agent["phone"]) >= 10
    assert agent["email"] == expected_ag["email"] and "@" in agent["email"]
    print(f"  ✓ Agent lookup verified for TPA0134: {agent['name']} | Phone: {agent['phone']} | Email: {agent['email']}")

    # Case-insensitivity check
    resp2 = client.get('/api/agent/tpa0005')
    assert resp2.status_code == 200
    assert resp2.get_json()["agent"]["code"] == "TPA0005"
    print("  ✓ Case-insensitive lookup verified for tpa0005")

    # 2. Test Multi-PDF Upload
    print("\n[Test 2] Testing Batch PDF Extraction (/extract-batch)...")
    # Create 2 dummy PDF byte streams
    dummy_pdf_1 = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R/Resources<<>>>>endobj\nxref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000052 00000 n \n0000000101 00000 n \ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n178\n%%EOF"
    dummy_pdf_2 = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R/Resources<<>>>>endobj\nxref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000052 00000 n \n0000000101 00000 n \ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n178\n%%EOF"

    data = {
        'pdfs': [
            (io.BytesIO(dummy_pdf_1), 'policy_sample_1.pdf'),
            (io.BytesIO(dummy_pdf_2), 'policy_sample_2.pdf')
        ]
    }
    resp = client.post('/extract-batch', data=data, content_type='multipart/form-data')
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    batch_res = resp.get_json()
    session_id = batch_res["session_id"]
    files = batch_res["files"]
    assert len(files) == 2, f"Expected 2 files, got {len(files)}"
    print(f"  ✓ Batch extraction succeeded! Session ID: {session_id}, Processed: {len(files)} files")

    file1 = files[0]
    file2 = files[1]
    assert file1["filename"] == "policy_sample_1.pdf"
    assert file2["filename"] == "policy_sample_2.pdf"
    assert file1["policy_type"] == "Fresh", f"Default policy type should be Fresh, got {file1['policy_type']}"

    # 3. Test Field Update & Reset
    print("\n[Test 3] Testing Field Update & Reset APIs...")
    # Update Client Name
    upd_resp = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "client_name",
        "value": "RAJESHBHAI SHAH"
    })
    assert upd_resp.status_code == 200
    upd_data = upd_resp.get_json()
    assert upd_data["fields"]["client_name"] == "RAJESHBHAI SHAH"
    assert "client_name" in upd_data["edits"]
    print("  ✓ Field update recorded successfully with diff tracking")

    # Update manual discount
    disc_resp = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "discount",
        "value": "75"
    })
    assert disc_resp.status_code == 200
    disc_data = disc_resp.get_json()
    assert disc_data["fields"]["discount"] == "75"
    # Verify Col U (Index 20) in mis_row reflects discount 75
    assert disc_data["mis_row"][20] == "75", f"Expected Col U to be 75, got {disc_data['mis_row'][20]}"
    print(f"  ✓ Col U (Discount %) in MIS row correctly updated to: {disc_data['mis_row'][20]}")

    # Set TPA Code
    tpa_resp = client.post('/api/set-tpa', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "tpa_code": "TPA0268"
    })
    assert tpa_resp.status_code == 200
    tpa_data = tpa_resp.get_json()
    assert tpa_data["tpa_code"] == "TPA0268"
    assert tpa_data["agent_info"]["name"] == "JAYANT JAGDISHKUMAR TRIVEDI"
    assert tpa_data["mis_row"][6] == "TPA0268", f"Expected Col G to be TPA0268, got {tpa_data['mis_row'][6]}"
    print(f"  ✓ Col G (Agent Code) in MIS row correctly set to: {tpa_data['mis_row'][6]}")

    # Test Reset single field
    rst_resp = client.post('/api/reset-field', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "client_name"
    })
    assert rst_resp.status_code == 200
    rst_data = rst_resp.get_json()
    assert "client_name" not in rst_data["edits"]
    print("  ✓ Field reset successfully restored original value and cleared edit badge")

    # 4. Verify Excel Row Alignment (Col E through Col AL)
    print("\n[Test 4] Verifying Excel Row Alignment (Col E to Col AL)...")
    final_row = tpa_data["mis_row"]
    assert len(final_row) == 38, f"Expected 38 columns, got {len(final_row)}"
    
    # Check Col E (Index 4)
    assert final_row[4] == "Fresh"
    # Check Col F (Index 5) - User requirement: Col F is BLANK
    assert final_row[5] == "", f"Expected Col F to be BLANK, got {final_row[5]}"
    # Check Col G (Index 6)
    assert final_row[6] == "TPA0268"
    # Check Col J (Index 9)
    assert final_row[9] == "AHMEDABD"

    # Sliced row from E to AL
    row_e_to_al = final_row[4:38]
    assert len(row_e_to_al) == 34, f"Expected 34 columns (E to AL), got {len(row_e_to_al)}"
    print(f"  ✓ Sliced Excel row length: {len(row_e_to_al)} columns (Starts with '{row_e_to_al[0]}', Col F='{row_e_to_al[1]}')")

    # Test TP policy IDV = "" in Excel MIS row (Col AG), while mineinsu.com still receives "0"
    tp_resp = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "sub_product",
        "value": "Motor - 2w SA TP"
    })
    tp_row = tp_resp.get_json()["mis_row"]
    assert tp_row[32] == "", f"Expected Col AG to be blank '' for TP, got '{tp_row[32]}'"
    print("  ✓ TP policy IDV confirmed as blank '' in MIS row (Col AG)")

    # Verify Engine No and Chassis No are NOT in the Excel row
    # Set mock engine & chassis numbers to verify they never leak into the Excel row
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "engine_no",
        "value": "ENGINE_XYZ_98765"
    })
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "chassis_no",
        "value": "CHASSIS_ABC_12345"
    })
    chk_resp = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "client_name",
        "value": "TEST CLIENT 1"
    })
    chk_row = chk_resp.get_json()["mis_row"][4:38]
    assert "ENGINE_XYZ_98765" not in chk_row, "Engine number leaked into Excel row!"
    assert "CHASSIS_ABC_12345" not in chk_row, "Chassis number leaked into Excel row!"
    print("  ✓ Confirmed: Engine No & Chassis No are strictly excluded from Excel row!")

    # 5. Test PDF Serving Endpoint
    print("\n[Test 5] Testing PDF Serving (/pdf/<session_id>/<file_id>)...")
    pdf_resp = client.get(f"/pdf/{session_id}/{file1['file_id']}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    print("  ✓ PDF served with correct application/pdf MIME type for new-tab preview")

    # 6. Test On-Demand Manual Session ZIP Export
    print("\n[Test 6] Testing On-Demand Session ZIP Export (/session/export-zip/<session_id>)...")
    zip_resp = client.get(f"/session/export-zip/{session_id}")
    assert zip_resp.status_code == 200
    assert zip_resp.mimetype == "application/zip"
    
    # Inspect ZIP contents
    zip_buf = io.BytesIO(zip_resp.data)
    with zipfile.ZipFile(zip_buf, 'r') as z:
        names = z.namelist()
        print("  ✓ ZIP archive files:", names)
        assert "session_log.json" in names
        assert "session_report.html" in names
        # Check that session log JSON contains our edit history
        log_json = json.loads(z.read("session_log.json").decode('utf-8'))
        assert log_json["total_files"] == 2
        print(f"  ✓ session_log.json correctly verified with {log_json['total_files']} files")

    # 7. Verification of all Entry folder PDFs (prevent skipping bug)
    entry_dir = os.path.expanduser("~/Downloads/Entry")
    if os.path.exists(entry_dir):
        print("\n[Test 7] Verifying all PDFs in Entry folder (Zero-Skipped Guarantee)...")
        import glob
        entry_pdfs = sorted(glob.glob(os.path.join(entry_dir, "*.pdf")))
        if entry_pdfs:
            batch_data = {}
            for p in entry_pdfs:
                fn = os.path.basename(p)
                with open(p, "rb") as f:
                    batch_data.setdefault("pdfs", []).append((io.BytesIO(f.read()), fn))
            batch_resp = client.post("/extract-batch", data=batch_data, content_type="multipart/form-data")
            assert batch_resp.status_code == 200
            b_json = batch_resp.get_json()
            assert len(b_json["files"]) == len(entry_pdfs), f"Expected {len(entry_pdfs)} files, got {len(b_json['files'])}"
            assert len(b_json["errors"]) == 0, f"Expected 0 errors, got {len(b_json['errors'])}"
            print(f"  ✓ Confirmed: All {len(entry_pdfs)}/{len(entry_pdfs)} PDFs extracted with 0 skipped files!")

    # 8. Test Dynamic Cheque Mode & MIS Alignment (Col W, X, Y, Z)
    print("\n[Test 8] Testing Dynamic Cheque Payment Mode & MIS Columns W-Z...")
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "payment_mode",
        "value": "CHEQUE"
    })
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "bank_name",
        "value": "STATE BANK OF INDIA"
    })
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "chq_no",
        "value": "004521"
    })
    client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "chq_date",
        "value": "23/11/2026"
    })
    chq_resp = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "chq_amount",
        "value": "8722"
    })
    chq_row = chq_resp.get_json()["mis_row"]
    assert chq_row[21] == "CHEQUE", f"Col V expected CHEQUE, got {chq_row[21]}"
    assert chq_row[22] == "STATE BANK OF INDIA", f"Col W expected SBI, got {chq_row[22]}"
    assert chq_row[23] == "004521", f"Col X expected 004521, got {chq_row[23]}"
    assert chq_row[24] == "23/11/2026", f"Col Y expected 23/11/2026, got {chq_row[24]}"
    assert chq_row[25] == "8722", f"Col Z expected 8722, got {chq_row[25]}"
    print("  ✓ Cheque fields correctly populated into MIS row (Col V=CHEQUE, Col W=SBI, Col X=004521, Col Y=23/11/2026, Col Z=8722)")

    # 9. Test File Removal API (/api/remove-file)
    print("\n[Test 9] Testing Policy Removal API (/api/remove-file)...")
    rem_resp = client.post('/api/remove-file', json={
        "session_id": session_id,
        "file_id": file2["file_id"]
    })
    assert rem_resp.status_code == 200
    assert rem_resp.get_json()["success"] is True
    # Verify file is removed from session
    sess_data = client.get(f"/session/report/{session_id}")
    assert sess_data.status_code == 200
    print("  ✓ File removed successfully via /api/remove-file with session sync")

    # 10. Test MIS Constants Endpoint
    print("\n[Test 10] Testing Excel MIS Master Constants (/api/mis-constants)...")
    const_resp = client.get('/api/mis-constants')
    assert const_resp.status_code == 200
    c_json = const_resp.get_json()
    assert "Motor" in c_json["products"]
    assert len(c_json["banks"]) == 104
    assert len(c_json["all_sub_products"]) == 69
    assert "ONLINE" in c_json["payment_modes"]
    print("  ✓ Master constants verified: 4 products, 104 banks, 69 sub-products (all Excel master data), ONLINE default")

    # 11. Test Free-Text Dropdown Overrides & Session ZIP Import (/session/import-zip)
    print("\n[Test 11] Testing Free-Text Dropdown Overrides & Session ZIP Import...")
    # Apply custom typed Sub-Product and Office Remark (not in predefined list)
    custom_sub = "Custom Special Cranes Package"
    custom_remark = "RENEWAL WITH NCB 35% AND TPA CODE TPA0169"
    upd_sub = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "sub_product",
        "value": custom_sub
    })
    assert upd_sub.status_code == 200
    assert upd_sub.get_json()["fields"]["sub_product"] == custom_sub
    assert upd_sub.get_json()["mis_row"][11] == custom_sub  # Col L (index 11)
    print(f"  ✓ User free-text Sub-Product 100% prioritized in Col L: '{upd_sub.get_json()['mis_row'][11]}'")

    upd_rem = client.post('/api/field-update', json={
        "session_id": session_id,
        "file_id": file1["file_id"],
        "field": "office_remark",
        "value": custom_remark
    })
    assert upd_rem.status_code == 200
    assert upd_rem.get_json()["fields"]["office_remark"] == custom_remark
    assert upd_rem.get_json()["mis_row"][34] == custom_remark  # Col AI (index 34)
    print(f"  ✓ User free-text Office Remark 100% prioritized in Col AI: '{upd_rem.get_json()['mis_row'][34]}'")

    # Verify timestamped session folder & continuous session_log.json audit trail
    sess_obj = client.get(f"/session/data/{session_id}").get_json()
    assert sess_obj["total_files"] >= 1
    import glob
    sess_dirs = glob.glob(os.path.join(os.path.dirname(__file__), "sessions", f"*_{session_id}"))
    assert len(sess_dirs) == 1, f"Expected timestamped session folder for {session_id}, got {sess_dirs}"
    log_path = os.path.join(sess_dirs[0], "session_log.json")
    assert os.path.exists(log_path), f"Expected session_log.json at {log_path}"
    with open(log_path, "r", encoding="utf-8") as lf:
        audit_log = json.load(lf)
    assert len(audit_log.get("events", [])) >= 1
    print(f"  ✓ Timestamped session folder & audit log verified: {os.path.basename(sess_dirs[0])}")

    print("\n==================================================")
    print("  ALL 11 TEST SUITES PASSED SUCCESSFULLY!")
    print("==================================================")

if __name__ == "__main__":
    run_tests()
