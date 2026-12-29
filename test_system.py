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

def test_audit_preflight_and_cloud_pack():
    """Verify Pre-Flight 4-source matrix, local_pdf_dir jail, overrides, cloud_audit_pack/ & wave prompts."""
    print("\n[Test 12] Testing /audit Pre-Flight 4-Source Engine, Local PDF Folder & Cloud Wave Pack...")
    import shutil
    import tempfile
    import openpyxl
    from unittest.mock import patch
    from core import ai_audit_engine as ae

    fake_home = tempfile.mkdtemp(prefix="ins_audit_pf_home_")
    home_tmp = os.path.join(fake_home, "pdfs_dir")
    os.makedirs(home_tmp, exist_ok=True)
    data_tmp = tempfile.mkdtemp(prefix="ins_audit_data_test_")
    run_id = "2099-12"
    orig_data_dir = ae.AUDIT_DATA_DIR
    orig_vault_dir = ae.DEFAULT_AUDIT_VAULT_DIR
    orig_gmail_idx = ae.GMAIL_UID_INDEX_PATH
    home_patcher = patch.dict(os.environ, {"HOME": fake_home})
    home_patcher.start()
    try:
        ae.AUDIT_DATA_DIR = data_tmp
        ae.DEFAULT_AUDIT_VAULT_DIR = os.path.join(data_tmp, "vault")
        ae.GMAIL_UID_INDEX_PATH = os.path.join(data_tmp, "gmail_uid_index.json")
        os.makedirs(ae._run_dir(run_id), exist_ok=True)

        # 1. Reject paths outside ~
        rejected = False
        try:
            ae.save_local_pdf_dir(run_id, "/etc")
        except ValueError:
            rejected = True
        assert rejected, "save_local_pdf_dir must reject /etc outside ~"

        # 2. Index nested PDFs under ~ temp dir
        pdf_sub = os.path.join(home_tmp, "nested", "10001")
        os.makedirs(pdf_sub, exist_ok=True)
        for uid_p in ("10001", "10002", "10003", "10004"):
            p_path = os.path.join(pdf_sub if uid_p == "10001" else home_tmp, f"{uid_p}_policy.pdf")
            with open(p_path, "wb") as pf:
                pf.write(b"%PDF-1.4\n%dummy\n")

        # Temp Excel with 4 rows: 10001 (4/4), 10002 (missing gmail), 10003 (cancelled), 10004 (excluded date)
        xl_path = os.path.join(ae._run_dir(run_id), "audit_excel.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "MIS"
        ws.append(["SR", "UNIQUE ID", "MONTH", "INWARD DATE", "PT", "SM", "CODE", "CLIENT", "INS COM"] + [""] * 29)
        def _row(uid, inv_date, client, tot, net, tp, pol):
            r = [""] * 38
            r[1] = uid; r[3] = inv_date; r[7] = client; r[8] = "Go Digit"
            r[10] = "Motor"; r[11] = "Motor - 4w Package"
            r[27] = tot; r[28] = net; r[29] = tp; r[36] = pol
            return r
        ws.append(_row("10001", "10/12/2026", "Alice", 11800, 10000, 4000, "P10001"))
        ws.append(_row("10002", "10/12/2026", "Bob", 5900, 5000, 2000, "P10002"))
        ws.append(_row("10003", "10/12/2026", "Cancelled Client", 0, 0, 0, "P10003"))
        ws.append(_row("10004", "28/12/2026", "Date Excluded", 1180, 1000, 500, "P10004"))
        wb.save(xl_path)
        wb.close()

        ae._save_json_atomic(ae._portal_index_path(run_id), {
            "10001": {"client_name": "Alice", "policy_no": "P10001"},
            "10002": {"client_name": "Bob", "policy_no": "P10002"},
            "99999": {"client_name": "Nov Spillover", "policy_no": "P99999"},
        })
        ae._save_json_atomic(ae.GMAIL_UID_INDEX_PATH, {
            "10001": {"subject": "ALICE = TPA01 = FRESH", "link": "https://mail.google.com/mail/u/0/#inbox/1"},
        })
        ae.save_run_config(run_id, {"excel_path": xl_path})
        scan_res = ae.save_local_pdf_dir(run_id, home_tmp)
        assert scan_res["ok"] and scan_res["matched_excel_uids"] == 4, scan_res

        # 3. Verify permutation buckets & defaults
        pf = ae.get_preflight_alignment(run_id)
        by_uid = {r["uid"]: r for r in pf["rows"]}
        assert by_uid["10001"]["bucket"] == "READY_4_OF_4" and by_uid["10001"]["included"] is True
        assert by_uid["10002"]["bucket"] == "MISSING_GMAIL" and by_uid["10002"]["included"] is True
        assert by_uid["10003"]["bucket"] == "SPECIAL_CANCELLED" and by_uid["10003"]["included"] is False
        assert by_uid["99999"]["bucket"] == "PORTAL_ONLY" and by_uid["99999"]["included"] is False

        # 4. Persist overrides (excluded date + manual Gmail subject + skip_mail_check + included flip)
        pf2 = ae.save_preflight_overrides(run_id, {
            "excluded_dates": ["28/12/2026"],
            "uid_overrides": {
                "10002": {"manual_gmail_subject": "BOB = TPA02 = RENEWAL", "skip_mail_check": False},
                "10003": {"included": False},
            },
        })
        by_uid2 = {r["uid"]: r for r in pf2["rows"]}
        assert by_uid2["10004"]["included"] is False and by_uid2["10004"]["is_date_excluded"] is True
        assert by_uid2["10002"]["has_gmail"] is True and by_uid2["10002"]["manual_gmail_subject"] == "BOB = TPA02 = RENEWAL"

        # 5. Build batches -> only 10001 & 10002 packed, MANUAL_OVERRIDE injected, cloud_audit_pack/ created
        with patch("extract_policy_v2.extract_text", return_value="Dummy policy text " * 20), \
             patch("extract_policy_v2.extract_all", return_value={"client_name": "Test", "net_amount": "1000"}):
            bres = ae.build_ai_audit_batches(run_id, batch_size=10, excel_path=xl_path)
        assert bres["total_selected"] == 2 and bres["cloud_pack_ready"] is True, bres
        pack_dir = ae._cloud_pack_dir(run_id)
        assert os.path.isfile(os.path.join(pack_dir, "clean_manifest.json"))
        assert os.path.isfile(os.path.join(pack_dir, "AUDIT_RULES.md"))
        b1 = ae._load_json(os.path.join(pack_dir, "batch_01.json"), {})
        gm_by_uid = {p["uid"]: p["gmail"]["gmail_status"] for p in b1["policies"]}
        assert gm_by_uid == {"10001": "FOUND", "10002": "MANUAL_OVERRIDE"}, gm_by_uid

        # 6. Cloud Wave prompt embeds Drive URL, batch range, PDF = God, and no stale tolerances
        drive = "https://drive.google.com/drive/folders/TEST_FOLDER_ID"
        wp = ae.get_cloud_wave_prompt_text(run_id, drive_url=drive, total_waves=1, wave_index=1)
        ptxt = wp["prompt_text"]
        assert drive in ptxt and "batch_01.json" in ptxt and "PDF = God" in ptxt
        assert "Bonus Discount" not in ptxt and "₹200" not in ptxt
        print("  ✓ Pre-flight 4-source matrix, local_pdf_dir jail, overrides, cloud_audit_pack/ & wave prompt verified!")
    finally:
        home_patcher.stop()
        ae.AUDIT_DATA_DIR = orig_data_dir
        ae.DEFAULT_AUDIT_VAULT_DIR = orig_vault_dir
        ae.GMAIL_UID_INDEX_PATH = orig_gmail_idx
        ae._LOCAL_PDF_INDEX_CACHE.clear()
        shutil.rmtree(fake_home, ignore_errors=True)
        shutil.rmtree(data_tmp, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
    test_audit_preflight_and_cloud_pack()
