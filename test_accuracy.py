#!/usr/bin/env python3
"""
test_accuracy.py - Comprehensive automated verification for v3 accuracy upgrades:
- Mail subject parsing (all 11 real Gmail subject formats)
- Commissionable Premium rules
- Red/Amber validation & CO mismatch detection
- Real PDF regression tests across Go Digit, Zuno, Bajaj, ICICI, Tata AIG, Liberty, Chola
- Automated Excel writer (isolated temp copy) + Unique ID update
- Full Flask extension API round-trip
"""

import contextlib
import glob
import io
import os
os.environ["INS_TEST_MODE"] = "1"
import shutil
import tempfile
import zipfile
import openpyxl

import app as app_mod
from app import app
from mail_parser import parse_mail_subject, fuse_mail_with_fields
from comm_rules import compute_comm_pre
from validator import validate_case
from extract_policy_v2 import extract_all
from excel_writer import AutomatedExcelWriter
from learning_engine import learning_engine
from policy_selector import select_policy_pdf


@contextlib.contextmanager
def isolated_excel_env():
    """Redirect app.excel_writer, learning_engine, and session_manager feedback log into a temp dir."""
    import session_manager as sm_mod
    orig_writer = app_mod.excel_writer
    orig_rules_path = learning_engine.rules_path
    orig_fb_path = learning_engine.feedback_path
    orig_rules_data = learning_engine._data
    orig_corr_log = sm_mod.CORRECTIONS_LOG_PATH
    with tempfile.TemporaryDirectory() as tmpdir:
        iso_writer = AutomatedExcelWriter()
        iso_writer.data_dir = tmpdir
        iso_writer.backup_dir = os.path.join(tmpdir, "excel_backups")
        iso_writer.session_excel_dir = os.path.join(tmpdir, "session_excels")
        iso_writer.settings_path = os.path.join(tmpdir, "app_settings.json")
        iso_writer.update_settings({
            "excel_mode": "single_master",
            "excel_filename": "TEST_ISOLATED.xlsx",
            "excel_trigger": "manual_and_close",
            "keep_backups": False,
        })
        app_mod.excel_writer = iso_writer
        learning_engine.rules_path = os.path.join(tmpdir, "learned_rules.json")
        learning_engine.feedback_path = os.path.join(tmpdir, "correction_feedback.jsonl")
        learning_engine._data = {"rules": {}}
        sm_mod.CORRECTIONS_LOG_PATH = learning_engine.feedback_path
        try:
            yield tmpdir, iso_writer
        finally:
            app_mod.excel_writer = orig_writer
            learning_engine.rules_path = orig_rules_path
            learning_engine.feedback_path = orig_fb_path
            learning_engine._data = orig_rules_data
            sm_mod.CORRECTIONS_LOG_PATH = orig_corr_log


def test_mail_parser():
    print("[1/6] Testing Mail Subject Parser...")
    cases = [
        ("GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW", {
            "reg_no_hint": "GJ01DS0858", "tpa_code": "TPA0134", "policy_type": "Fresh",
            "mail_co": "1190", "fuel_hint": "Petrol", "tw_type_hint": "SCOOTER", "wheeler_hint": "2W"
        }),
        ("GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD=PETROL/SCOOTER", {
            "reg_no_hint": "GJ01YP6122", "tpa_code": "TPA0002", "policy_type": "Fresh",
            "mail_co": "971", "wheeler_hint": "2W", "cover_hint": "SA OD", "tw_type_hint": "SCOOTER"
        }),
        ("GJ27FQ2423=TPA0196=RENEWAL=CO=1,395=TW=OD=PETROL/BIKE - 13035", {
            "reg_no_hint": "GJ27FQ2423", "tpa_code": "TPA0196", "policy_type": "Renewal",
            "mail_co": "1395", "tw_type_hint": "BIKE", "existing_unique_id": "13035"
        }),
        ("Viren Bhupatrai Rajyaguru - TPA1201 - FRESH - CO - 7410 - HOSPITAL CASH DAILY ALLOWANCE - AGE - 55 - 13033", {
            "client_name_hint": "Viren Bhupatrai Rajyaguru", "tpa_code": "TPA1201",
            "policy_type": "Fresh", "mail_co": "7410", "age_hint": "55", "existing_unique_id": "13033"
        }),
        ("GJ02EG8250=TPA0136=FRESH=CO=5345=PETROL=WITH ADDON=85 DIS - 13032", {
            "reg_no_hint": "GJ02EG8250", "tpa_code": "TPA0136", "mail_co": "5345",
            "office_remark": "WITH ADD ON", "discount": "85", "existing_unique_id": "13032"
        }),
        ("GJ27EB6007=TPA0173=ZUNO=4W=CO=16827=DIS 65=PETROL=WITH ADDON=FRESH - 13029", {
            "reg_no_hint": "GJ27EB6007", "tpa_code": "TPA0173", "wheeler_hint": "4W",
            "mail_co": "16827", "discount": "65", "office_remark": "WITH ADD ON", "policy_type": "Fresh"
        }),
        ("GJ18EF5637=TPA0018=FRESH=CO-9,634=Private CaR=OD=DIESEL=LIBERTY=95%=WITH ADDON/NCB=20%", {
            "reg_no_hint": "GJ18EF5637", "tpa_code": "TPA0018", "policy_type": "Fresh",
            "mail_co": "9634", "wheeler_hint": "4W", "cover_hint": "SA OD", "fuel_hint": "Diesel",
            "insurer_hint": "LIBERTY", "discount": "95", "ncb_hint": "20", "office_remark": "WITH ADD ON"
        }),
        ("GJ01XX1234=TPA0018=FRESH=CO-5,000=4W=87.5=NCB=35%", {
            "mail_co": "5000", "discount": "87.5", "ncb_hint": "35", "wheeler_hint": "4W"
        }),
    ]
    for subj, exp in cases:
        got = parse_mail_subject(subj, mail_date="Fri, Nov 27, 2026, 6:15 PM")
        assert got["mail_date"] == "27/11/2026", f"Date failed for {subj}: {got['mail_date']}"
        for k, v in exp.items():
            assert got[k] == v, f"Subject '{subj}' field '{k}': expected {v!r}, got {got[k]!r}"

    # P9.1 remark typos, ZD tokens & Motor/CV blank-discount NO IDEA default
    remark_cases = [
        ("GJ01AB1234=TPA0134=FRESH=REFERREAL", "REFERRED"),
        ("GJ01AB1234=TPA0134=FRESH=PREFERRD", "PREFERRED"),
        ("GJ01AB1234=TPA0134=FRESH=WITH =ADDON", "WITH ADD ON"),
        ("GJ01AB1234=TPA0134=FRESH=WITH = ADDON", "WITH ADD ON"),
        ("GJ01AB1234=TPA0134=FRESH=WITH ZD", "WITH ZD"),
        ("GJ01AB1234=TPA0134=FRESH=WITHOUT ZD", "WITHOUT ZD"),
        ("GJ01AB1234=TPA0134=FRESH=WITH OUT ZD", "WITHOUT ZD"),
    ]
    for subj, exp_rem in remark_cases:
        got = parse_mail_subject(subj)
        assert got["office_remark"] == exp_rem, f"Remark failed for {subj}: got {got['office_remark']!r}, expected {exp_rem!r}"

    mp_nodis = parse_mail_subject("GJ01AB1234=TPA0134=FRESH=CO=5000")
    assert fuse_mail_with_fields({"prod": "Motor", "sub_product": "Motor - 4w Package", "discount": ""}, mp_nodis)[0]["discount"] == "NO IDEA"
    assert fuse_mail_with_fields({"prod": "Commercial", "sub_product": "CV - 0 - 2500 Package", "discount": ""}, mp_nodis)[0]["discount"] == "NO IDEA"
    assert fuse_mail_with_fields({"prod": "Motor", "sub_product": "Motor - 4w Package", "discount": "70"}, mp_nodis)[0]["discount"] == "70"
    assert fuse_mail_with_fields({"prod": "Motor", "sub_product": "Motor - SA TP - 4w", "discount": ""}, mp_nodis)[0].get("discount", "") == ""
    assert fuse_mail_with_fields({"prod": "Health", "sub_product": "Health - Family", "discount": ""}, mp_nodis)[0].get("discount", "") == ""
    assert fuse_mail_with_fields({"prod": "SME", "sub_product": "SME - Fire", "discount": ""}, mp_nodis)[0].get("discount", "") == ""
    print("  ✓ All real Gmail subject patterns parsed cleanly")


def test_comm_rules():
    print("[2/6] Testing Commissionable Premium Rules...")
    assert compute_comm_pre("Motor - 4w Package", "Motor", "3285", "4107", "7392")[0] == "3285"
    assert compute_comm_pre("Motor - 2w Package", "Motor", "157", "1045", "1203")[0] == "1203"
    assert compute_comm_pre("Motor - 4w SA OD", "Motor", "7375", "", "7375")[0] == "7375"
    assert compute_comm_pre("Motor - SA TP - 2w", "Motor", "", "714", "714")[0] == "714"
    assert compute_comm_pre("CV - 3501 - 7500 Package", "Commercial", "7075", "16524", "23599")[0] == "23599"
    assert compute_comm_pre("SME - Fire", "SME", "", "", "1020")[0] == "1020"
    assert compute_comm_pre("SME  - Wc", "SME", "", "", "8791")[0] == "8791"
    assert compute_comm_pre("Health - Family ", "Health", "", "", "18180")[0] == "18180"
    # P10.2 Locked Marine Expiry Rule: strictly +1 year - 1 day (NEVER +3 months)
    from extract_policy_v2 import get_expiry
    assert get_expiry("Marine Cargo Specific Voyage Schedule\nNo expiry printed", "Bajaj Allianz General Insurance Co. Ltd", start_date="15/12/2026") == "14/12/2027"
    print("  ✓ All confirmed COMM PRE rules verified")


def test_validator():
    print("[3/6] Testing Red/Amber Cross-Validation Engine...")
    bad_fields = {
        "client_name": "TEST", "policy_no": "P123", "ins_com": "Go Digit",
        "prod": "Motor", "sub_product": "Motor - 4w Package",
        "od": "1278", "tp": "8527", "net_amount": "9805", "total_pre": "11",
        "comm_pre": "1278", "mail_co": "1190",
        "start_date": "26/11/2026", "expiry": "25/11/2026",
        "reg_no": "GJ27BE1628", "make": "YOUR DETAILS", "model": "CRETA",
        "fuel": "Diesel", "mfg_year": "2016", "sum_idv": "471862",
        "engine_no": "E1", "chassis_no": "C1",
    }
    res = validate_case(bad_fields, tpa_code="TPA0134")
    assert res["status"] == "ERROR"
    assert res["co_match"] is False
    joined = " | ".join(res["errors"])
    assert "COMM PRE MISMATCH" in joined
    assert "less than Net Amount" in joined
    assert "after Start Date" in joined
    assert "Invalid Vehicle Make" in joined

    bike_err = validate_case({
        "client_name": "BIKER", "policy_no": "3005/O/1/00/000", "ins_com": "ICICI",
        "prod": "Motor", "sub_product": "Motor - 2w SA OD",
        "od": "1127", "tp": "", "net_amount": "1127", "total_pre": "1330", "comm_pre": "1127",
        "start_date": "18/11/2026", "expiry": "17/11/2027",
        "reg_no": "GJ27FY1187", "make": "BAJAJ", "model": "PULSAR 125",
        "tw_type": "SCOOTER", "fuel": "Petrol", "mfg_year": "2025", "sum_idv": "68880",
        "engine_no": "E1", "chassis_no": "C1",
    }, tpa_code="TPA0134")
    assert bike_err["status"] == "ERROR" and any("BIKE" in e for e in bike_err["errors"])
    print("  ✓ Validator catches CO mismatch, truncated total, inverted dates, junk make, and Bike/Scooter mismatch")


def test_real_pdfs():
    print("[4/6] Testing Real Session PDF Regression Suite...")
    all_pdfs = glob.glob(os.path.join(os.path.dirname(__file__), "sessions/*/pdfs/*.pdf"))
    checks = [
        ("248c62e6_DG_4WAG_SCHEDULEHC_D309373994", {
            "sub_product": "Motor - 4w Package", "total_pre": "11570", "net_amount": "9805",
            "od": "1278", "tp": "8527", "comm_pre": "1278", "make": "HYUNDAI", "model": "CRETA",
            "start_date": "26/11/2026", "expiry": "25/11/2027",
        }),
        ("6ff68b3d_710308372.pdf", {
            "sub_product": "Motor - 4w SA OD", "total_pre": "13477", "net_amount": "11421",
            "comm_pre": "11421", "make": "TATA MOTORS", "model": "NEXON", "sum_idv": "911072",
            "start_date": "22/11/2026", "expiry": "21/11/2027",
        }),
        ("779ec1c3_OG-27-2202-1801-00033595.pdf", {
            "sub_product": "Motor - 4w Package", "total_pre": "8722", "net_amount": "7392",
            "od": "3285", "tp": "4107", "comm_pre": "3285", "make": "HONDA", "model": "AMAZE",
        }),
        ("90393314_Policy.pdf", {
            "sub_product": "Motor - 2w Package", "total_pre": "1419", "net_amount": "1203",
            "od": "157", "tp": "1045", "comm_pre": "1203", "make": "TVS", "model": "JUPITER", "tw_type": "SCOOTER",
        }),
        ("bffe3975_3005_O_463055557_00_B00.pdf", {
            "sub_product": "Motor - 2w SA OD", "total_pre": "1330", "net_amount": "1127",
            "comm_pre": "1127", "make": "BAJAJ", "model": "PULSAR 125", "tw_type": "BIKE",
            "start_date": "18/11/2026", "expiry": "17/11/2027",
        }),
        ("a47dc1ab_9910_Travel_policy_schedule_304", {
            "sub_product": "Health - Travel", "total_pre": "1093", "net_amount": "1093",
            "comm_pre": "1093", "start_date": "29/11/2026", "expiry": "07/12/2026",
        }),
        ("79fdf4a9_SHILPA_R_VORA_-_LIBERTY_SUPER_T", {
            "sub_product": "Health -Top up / Super Top Up", "total_pre": "2531", "net_amount": "2145", "comm_pre": "2145",
        }),
        ("c041347d_4172_464105631_00_000.pdf", {
            "prod": "Health", "total_pre": "11281", "net_amount": "10781", "comm_pre": "10781",
        }),
        ("3a5e3422_6108688363-00.pdf", {
            "sub_product": "Motor - SA TP - 2w", "total_pre": "842", "net_amount": "714",
            "comm_pre": "714", "tw_type": "SCOOTER", "sum_idv": "0",
        }),
        ("180c0875_DAYARAM.pdf", {
            "prod": "Commercial", "sub_product": "CV - 2501 - 3500 Package",
            "cc": "3200", "total_pre": "22220", "net_amount": "20608",
            "comm_pre": "20608", "sum_idv": "650000", "start_date": "26/11/2026", "expiry": "25/11/2027",
        }),
        ("1f2075ef_Tata_AIG_Motor_Policy_Schedule_3184_6206979860.pdf", {
            "sub_product": "Motor - 4w SA OD", "total_pre": "17131", "net_amount": "14517",
            "comm_pre": "14517", "sum_idv": "540000", "start_date": "23/11/2026", "expiry": "22/11/2027",
        }),
        ("98d5c3e4_Tata_AIG_Motor_Policy_Schedule_3184_6203806339.pdf", {
            "sub_product": "Motor - 4w Package", "total_pre": "20024", "net_amount": "16970",
            "od": "12879", "tp": "4091", "comm_pre": "12879", "sum_idv": "532918", "ncb": "50",
        }),
        ("1d2b4345_Tata_AIG_Motor_Policy_Schedule_3187_6103017220-02.pdf", {
            "sub_product": "Motor - 2w Package", "ncb": "25",
        }),
        ("6b48c10a_Tata_AIG_Motor_Policy_Schedule_3187_6102945319-02.pdf", {
            "sub_product": "Motor - 2w Package", "ncb": "45",
        }),
        ("71ac7bac_Tata_AIG_Motor_Policy_Schedule_3184_6206989725.pdf", {
            "ncb": "20",
        }),
        ("92583735_6105590132.pdf", {
            "sub_product": "Motor - 2w Package", "total_pre": "892", "net_amount": "756",
            "comm_pre": "756", "sum_idv": "18536",
        }),
        ("fa5d3f29_Policy__44_.pdf", {
            "sub_product": "Motor - 2w SA OD", "cc": "110", "total_pre": "1145", "net_amount": "971",
            "od": "971", "comm_pre": "971", "sum_idv": "84927", "start_date": "04/12/2026", "expiry": "03/12/2027",
        }),
        ("8ce4f550_ECIPolicyPdf__12_.pdf", {
            "prod": "SME", "total_pre": "4990", "net_amount": "4228", "comm_pre": "4228", "sum_idv": "200000",
        }),
        ("2d26a0e5_OG-27-2202-4056-00014773__1_.pdf", {
            "sub_product": "SME - Fire", "total_pre": "26288", "net_amount": "22278", "comm_pre": "22278", "sum_idv": "38000000",
        }),
        ("db6b16f7_DG_4WAG_SCHEDULEHC_D310744019_D310744019_1795755276565.pdf", {
            "sub_product": "Motor - 4w Package", "total_pre": "20928", "net_amount": "17736",
            "od": "9109", "tp": "8627", "comm_pre": "9109", "sum_idv": "1507200",
        }),
        ("ba2cef6e_262186556600.pdf", {
            "policy_no": "262186556600", "sub_product": "Motor - SA TP - 4w",
            "make": "HYUNDAI MOTORS", "model": "CRETA", "cc": "1396", "mfg_year": "2015",
            "total_pre": "4774", "net_amount": "4046", "tp": "4046", "comm_pre": "4046",
        }),
        ("56001d1d_Policy_POCMVGC0101144264.pdf", {
            "policy_no": "POCMVGC0101144264", "sub_product": "CV - 20001 - 40000 Package",
            "make": "TATA MOTORS", "model": "LPK 3118", "cc": "35000",
            "total_pre": "51692", "net_amount": "48649", "od": "4599", "tp": "44050", "comm_pre": "48649",
        }),
        ("f38814b8_AVO_2311_20146710.pdf", {
            "make": "MARUTI SUZUKI INDIA LTD", "model": "THE NEW BALENO SIGMA DIESEL", "cc": "1248", "mfg_year": "2016",
            "total_pre": "6747", "net_amount": "5718", "od": "1727", "tp": "3991", "comm_pre": "1727",
        }),
        ("70485afe_VPC2113183000100.pdf", {
            "make": "HONDA MOTORS LTD.", "cc": "1199", "mfg_year": "2017",
            "total_pre": "7340", "net_amount": "6220", "od": "2189", "tp": "4031", "comm_pre": "2189",
        }),
        ("6285b419_AMISHKUMAR_PIYUSHKUMAR_DAVE.pdf", {
            "client_name": "AMISHKUMAR PIYUSHKUMAR DAVE",
            "policy_no": "202540020126790279400000",
            "prod": "Motor", "sub_product": "Motor - 4w SA OD",
            "make": "MAHINDRA & MAHINDRA", "model": "XUV 700",
            "cc": "2184", "mfg_year": "2025", "ncb": "20", "fuel": "Diesel",
            "sum_idv": "1850000", "od": "2474", "net_amount": "9634", "total_pre": "11368", "comm_pre": "9634",
            "start_date": "02/12/2026", "expiry": "01/12/2027",
            "intermediary": "KALPESH M RAJESHBHAI OSWAL",
        }),
        ("15e5d54e_Policy__46_.pdf", {
            "client_name": "RITA SHAILESHWAR DESAI",
            "policy_no": "OG-27-2202-1802-00042500",
            "sub_product": "Motor - 2w Package", "tw_type": "SCOOTER",
            "make": "HONDA", "model": "ACTIVA", "cc": "110", "mfg_year": "2013",
            "engine_no": "608580", "chassis_no": "8609859",
            "sum_idv": "22474", "start_date": "30/11/2026", "expiry": "29/11/2027",
            "total_pre": "1404", "net_amount": "1190", "comm_pre": "1190",
        }),
    ]
    tested = 0
    for pat, exp in checks:
        matches = [p for p in all_pdfs if pat in p]
        if not matches:
            continue
        tested += 1
        d = extract_all(matches[0])
        for k, v in exp.items():
            assert d[k] == v, f"{pat} -> {k}: expected {v!r}, got {d[k]!r}"
        val = validate_case(d, tpa_code="TPA0134")
        assert val["status"] == "OK", f"{pat} failed validation: {val['errors']}"
    if tested == 0:
        with tempfile.TemporaryDirectory() as td:
            syn = os.path.join(td, "DG_SYN_4W.pdf")
            _make_policy_pdf(syn, "Private Car Package Policy Schedule", "D309373994", "26/11/2026", "25/11/2027", reg_no="GJ27BE1628")
            d = extract_all(syn)
            assert d["policy_no"] == "D309373994" and d["reg_no"] == "GJ27BE1628"
        print("  ⚠ Ephemeral session PDFs cleared on server shutdown; verified self-contained Go Digit PDF extraction cleanly")
    else:
        print(f"  ✓ All {tested} real multi-insurer PDFs extracted & validated with 0 errors")


def _get_or_make_sample_digit_pdf(tmpdir):
    existing = glob.glob(os.path.join(os.path.dirname(__file__), "sessions/*/pdfs/*248c62e6*"))
    if existing:
        return existing[0]
    p = os.path.join(tmpdir, "DG_4WAG_SCHEDULEHC_D309373994.pdf")
    _make_rich_digit_pdf(p)
    return p


def _make_rich_digit_pdf(path):
    lines = [
        "Go Digit General Insurance Limited",
        "Private Car Package Policy Schedule",
        "Policy Number: D309373994",
        "Insured Name: PATEL MADHUBEN MUKESHBHAI",
        "Registration No: GJ27BE1628",
        "HYUNDAI - CRETA",
        "Make: HYUNDAI",
        "Model: CRETA",
        "Fuel Type: Diesel",
        "Cubic Capacity / GVW: 1582",
        "Year of Mfg: 2016",
        "Engine No: G4FDGZ998811",
        "Chassis No: MALC281ULGM123456",
        "Period of Insurance: From 26/11/2026 To 25/11/2027",
        "Total IDV: 471862",
        "Total Own Damage Premium (A): 1278.00",
        "Total Act Premium (B): 8527.00",
        "Net Premium (A+B): 9805.00",
        "Final Premium: 11570.00",
        "No Claim Bonus: 25%",
    ]
    ops = ["BT", "/F1 11 Tf", "50 760 Td"]
    for idx, ln in enumerate(lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            ops.append("0 -16 Td")
        ops.append(f"({esc}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    with open(path, "wb") as f:
        f.write(out)


def test_excel_writer():
    print("[5/6] Testing Automated Excel Writer (isolated temp workbook)...")
    with tempfile.TemporaryDirectory() as tmpdir:
        target = os.path.join(tmpdir, "TEST_AUTO.xlsx")
        writer = AutomatedExcelWriter(target_path=target)
        res = writer.append_or_update_case({
            "client_name": "TEST AUTOMATED CLIENT",
            "ins_com": "Go Digit General Insurance  Limited",
            "prod": "Motor",
            "sub_product": "Motor - 4w Package",
            "cc": "1582",
            "reg_no": "GJ27BE1628",
            "make": "HYUNDAI",
            "model": "CRETA",
            "mfg_year": "2016",
            "ncb": "25",
            "fuel": "Diesel",
            "discount": "85",
            "payment_mode": "ONLINE",
            "total_pre": "11570",
            "net_amount": "9805",
            "tp": "8527",
            "od": "1278",
            "comm_pre": "1278",
            "sum_idv": "471862",
            "office_remark": "WITH ADD ON",
            "expiry": "25/11/2027",
            "policy_no": "TEST-POL-9999",
            "intermediary": "ANJANA MANISHKUMAR SUTHAR",
        }, policy_type="Fresh", tpa_code="TPA0134", login_date="27/11/2026")
        assert res["success"] and res["row_num"] >= 2, res

        upd = writer.update_unique_id("13099", policy_no="TEST-POL-9999")
        assert upd["success"] and upd["row_num"] == res["row_num"]

        wb = openpyxl.load_workbook(target, data_only=False)
        ws = wb["MIS"]
        r = res["row_num"]
        assert ws.cell(r, 1).value == f"=+A{r-1}+1"
        assert ws.cell(r, 2).value == 13099
        assert ws.cell(r, 5).value == "Fresh"
        assert ws.cell(r, 6).value == "=VLOOKUP(G:G,'AGENT DETAILS'!C:D,2,0)"
        assert ws.cell(r, 7).value == "TPA0134"
        assert ws.cell(r, 32).value == 1278
        assert ws.cell(r, 37).value == "TEST-POL-9999"
    print("  ✓ Automated Excel Writer verified (formulas, numeric types, Unique ID update)")


def test_extension_api_roundtrip():
    print("[6/6] Testing Extension + Workstation API Round-Trip...")
    client = app.test_client()

    with isolated_excel_env() as (tmpdir, _):
        # 1. Gmail sends subject
        r1 = client.post("/api/case/from-mail", json={
            "subject": "GJ27BE1628=TPA0134=FRESH=CO=1,278=DIESEL=WITH ADDON=85 DIS",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "thread-abc-123"
        })
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["ok"] and d1["mail_parsed"]["mail_co"] == "1278"
        assert d1["attachment_folder"].startswith("1_27-11-2026_GJ27BE1628_TPA0134")

        # 2. User uploads Go Digit PDF -> auto-fuses queued mail!
        p_digit = _get_or_make_sample_digit_pdf(tmpdir)
        with open(p_digit, "rb") as f:
            r2 = client.post("/extract-batch", data={
                "pdfs": (io.BytesIO(f.read()), "DG_D309373994.pdf")
            }, content_type="multipart/form-data")
        assert r2.status_code == 200
        rec = r2.get_json()["files"][0]
        fid = rec["file_id"]
        assert rec["tpa_code"] == "TPA0134"
        assert rec["fields"]["office_remark"] == "WITH ADD ON"
        assert rec["fields"]["discount"] == "85"
        assert rec["validation"]["co_match"] is True
        assert rec["validation"]["status"] == "OK"

        # 3. Client Master Group Code captured
        r3 = client.post("/api/case/client-code", json={"file_id": fid, "group_code": "12899"})
        assert r3.status_code == 200 and r3.get_json()["client_group_code"] == "12899"

        # 4. Portal active payload includes agent email/phone + group code
        r4 = client.get("/api/case/active")
        assert r4.status_code == 200
        act = r4.get_json()
        assert act["client_group_code"] == "12899"
        from core.agent_db import agent_db
        expected_ag = agent_db.get_agent("TPA0134")
        assert expected_ag is not None, "Expected TPA0134 in local agent workbook"
        assert act["agent_info"]["phone"] == expected_ag["phone"] and len(expected_ag["phone"]) >= 10

        # 5. Top 50 Records Unique ID captured by Policy No (pure Unique ID only, no leading dash!)
        r5 = client.post("/api/case/unique-id", json={"policy_no": "D309373994", "unique_id": "13099"})
        assert r5.status_code == 200
        assert r5.get_json()["reply_text"] == "13099"

        # 6. Gmail reply info fetched strictly by thread_id + subject (never returns another email's ID!)
        r6 = client.get("/api/case/reply-info?thread_id=thread-abc-123&subject=GJ27BE1628%3DTPA0134%3DFRESH%3DCO%3D1%2C278%3DDIESEL%3DWITH%20ADDON%3D85%20DIS")
        assert r6.status_code == 200 and r6.get_json()["reply_text"] == "13099"
        r6_other = client.get("/api/case/reply-info?thread_id=other-email-xyz&subject=GJ99ZZ0000%3DTPA0999%3DFRESH")
        assert r6_other.status_code == 404, f"Unmatched email must NOT fall back to 13099! Got {r6_other.status_code} {r6_other.get_json()}"
    print("  ✓ Full Gmail -> Extractor -> Portal -> Unique ID -> Reply API round-trip passed!")


def _write_minimal_text_pdf(path, body_text):
    """Create a tiny valid 1-page PDF readable by pdftotext without external libraries."""
    escaped = body_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >>\nstream\n".encode("latin1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin1"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin1"))
    with open(path, "wb") as f:
        f.write(out)


def test_zip_policy_selection_and_ingest():
    print("[7/7] Testing Gmail ZIP Unpack, Policy-Only Selection, Switch & Live Sync...")
    client = app.test_client()

    with tempfile.TemporaryDirectory() as tmpdir:
        p_digit = _get_or_make_sample_digit_pdf(tmpdir)
        pan_pdf = os.path.join(tmpdir, "Ramesh_PAN_Card.pdf")
        passport_pdf = os.path.join(tmpdir, "Passport_Scan.pdf")
        _write_minimal_text_pdf(pan_pdf, "INCOME TAX DEPARTMENT PERMANENT ACCOUNT NUMBER PAN CARD")
        _write_minimal_text_pdf(passport_pdf, "REPUBLIC OF INDIA PASSPORT KYC")

        # 1. Direct selector test
        best, ranked = select_policy_pdf([pan_pdf, p_digit, passport_pdf])
        assert best == p_digit, f"Expected real policy PDF {p_digit}, got {best} (ranked={ranked})"

        # 2. /extract-batch with a Gmail-like mixed .zip (must extract ONLY the 1 policy PDF)
        zip_bytes = io.BytesIO()
        with zipfile.ZipFile(zip_bytes, "w") as z:
            z.write(pan_pdf, arcname="Ramesh_PAN_Card.pdf")
            z.write(passport_pdf, arcname="Passport_Scan.pdf")
            z.write(p_digit, arcname="DG_Policy_Copy.pdf")
            z.writestr("WhatsApp_Image_1.jpg", b"\xff\xd8\xff\xe0fakejpeg")
        zip_bytes.seek(0)

        rb = client.post(
            "/extract-batch",
            data={"pdfs": (zip_bytes, "attachments.zip")},
            content_type="multipart/form-data",
        )
        assert rb.status_code == 200
        db = rb.get_json()
        assert len(db["files"]) == 1, f"Expected ONLY 1 policy PDF extracted, got {len(db['files'])}"
        assert db["files"][0]["filename"] == "DG_Policy_Copy.pdf"
        assert len(db["files"][0]["other_documents"]) == 3
        assert len(db["files"][0]["candidate_pdfs"]) == 3

        # 3. /api/case/ingest-download in a simulated Downloads/insurance_cases/<folder>/attachments.zip
        case_dir = os.path.join(tmpdir, "2026-11-27_GJ27BE1628_TPA0134")
        os.makedirs(case_dir, exist_ok=True)
        dl_zip = os.path.join(case_dir, "mail_attachments.zip")
        with zipfile.ZipFile(dl_zip, "w") as z:
            z.write(pan_pdf, arcname="PAN_Card.pdf")
            z.write(p_digit, arcname="Motor_Policy_DG.pdf")
            z.writestr("RC_Front.jpg", b"\xff\xd8\xff\xe0jpg")

        ri = client.post("/api/case/ingest-download", json={
            "file_path": dl_zip,
            "folder": "2026-11-27_GJ27BE1628_TPA0134",
            "subject": "GJ27BE1628=TPA0134=FRESH=CO=1,278=DIESEL=WITH ADDON=85 DIS",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "thread-zip-777",
        })
        assert ri.status_code == 200
        di = ri.get_json()
        assert di["ok"] and di["selected_pdf"] == "Motor_Policy_DG.pdf"
        assert os.path.isfile(os.path.join(case_dir, "Motor_Policy_DG.pdf"))
        assert os.path.isfile(os.path.join(case_dir, "PAN_Card.pdf"))
        assert os.path.isfile(os.path.join(case_dir, "RC_Front.jpg"))
        assert not os.path.exists(dl_zip), "Redundant zip should be cleaned after successful unpack"
        assert di["record"]["tpa_code"] == "TPA0134"
        assert di["record"]["validation"]["co_match"] is True

        # 4. /api/session/latest includes the ingested policy AND falls back if stale session_id passed
        fid = di["file_id"]
        sid = di["session_id"]
        rs = client.get(f"/api/session/latest?session_id={sid}")
        assert rs.status_code == 200
        assert any(rec["file_id"] == fid for rec in rs.get_json()["files"])
        rs_stale = client.get("/api/session/latest?session_id=stale_old_id")
        assert rs_stale.status_code == 200 and rs_stale.get_json()["session_id"] == sid

        # 5. /api/case/<file_id>/switch-pdf allows fallback switching to another PDF in case_dir
        rsw = client.post(f"/api/case/{fid}/switch-pdf", json={"session_id": sid, "filename": "PAN_Card.pdf"})
        assert rsw.status_code == 200 and rsw.get_json()["record"]["filename"] == "PAN_Card.pdf"

        # 6. Sequential folder naming 1_, 2_ & duplicate thread_id reuse in a fresh session
        from session_manager import session_manager
        fresh_sess = session_manager.get_or_create_session(None)
        rm1 = client.post("/api/case/from-mail", json={
            "subject": "GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "seq-t1",
        }).get_json()
        assert rm1["case_seq"] == 1 and rm1["attachment_folder"].startswith("1_27-11-2026_GJ01DS0858_TPA0134")
        rm1_dup = client.post("/api/case/from-mail", json={
            "subject": "GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "seq-t1",
        }).get_json()
        assert rm1_dup["attachment_folder"] == rm1["attachment_folder"], "Same thread_id should reuse 1_ folder"
        rm2 = client.post("/api/case/from-mail", json={
            "subject": "GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD=PETROL/SCOOTER",
            "mail_date": "Fri, Nov 27, 2026, 6:06 PM",
            "thread_id": "seq-t2",
        }).get_json()
        assert rm2["case_seq"] == 2 and rm2["attachment_folder"].startswith("2_27-11-2026_GJ01YP6122_TPA0002")

        # 7. Step 1, 2 & 4 checks: non-motor SME reg_no cleared, bleed trimmed, correction log working
        from extract_policy_v2 import _fix_name
        assert _fix_name("Agrawal Sandeep Insured's GST") == "Agrawal Sandeep"
        sme_p = glob.glob(os.path.join(os.path.dirname(__file__), "sessions/*/pdfs/*0de603f1*"))
        if sme_p:
            sme_d = extract_all(sme_p[0])
            assert sme_d["prod"] == "SME" and sme_d["reg_no"] == "", f"SME shouldn't set reg_no=Pending, got {sme_d['reg_no']!r}"
        santro_p = glob.glob(os.path.join(os.path.dirname(__file__), "sessions/*/pdfs/*9431d734*"))
        if santro_p:
            sd = extract_all(santro_p[0])
            assert sd["model"] == "SANTRO XING", f"Expected trimmed model 'SANTRO XING', got {sd['model']!r}"

        fb_log = os.path.join(tmpdir, "feedback.jsonl")
        session_manager._log_correction(
            {"session_id": "t", "file_id": "f", "filename": "real_bajaj.pdf", "fields": {"ins_com": "Bajaj", "prod": "Motor", "sub_product": "Motor - 4w Package"}},
            "model", "Pending", "CRETA", log_path=fb_log
        )
        summ = session_manager.get_corrections_summary(log_path=fb_log)
        assert summ["total"] == 1 and summ["recent"][0]["corrected_to"] == "CRETA"
        assert client.get("/api/corrections").status_code == 200

    print("  ✓ Mixed Gmail ZIP unpack, Policy-only selection, 1_/2_ Indian date folders, cleanup & feedback log verified!")


def test_sequence_uniqueness_and_smart_advance():
    print("[8/8] Testing Sequence Uniqueness (#1/#2) & Smart Completion Auto-Advance...")
    from session_manager import session_manager
    client = app.test_client()

    with isolated_excel_env() as (tmpdir, _):
        p_digit = _get_or_make_sample_digit_pdf(tmpdir)
        fresh_sess = session_manager.get_or_create_session(None)
        sid = fresh_sess["session_id"]
        session_manager.pending_mails.clear()

        # 1. Two DIFFERENT emails even with colliding DOM thread_id MUST get #1 (1_) and #2 (2_)
        m1 = client.post("/api/case/from-mail", json={
            "subject": "GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD=PETROL/SCOOTER",
            "mail_date": "Fri, Nov 27, 2026, 6:06 PM",
            "thread_id": "shared-inbox-dom-id",
        }).get_json()
        assert m1["case_seq"] == 1 and m1["attachment_folder"].startswith("1_27-11-2026_GJ01YP6122_TPA0002"), m1

        m2 = client.post("/api/case/from-mail", json={
            "subject": "GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "shared-inbox-dom-id",
        }).get_json()
        assert m2["case_seq"] == 2, f"Expected seq=2, got {m2}"
        assert m2["attachment_folder"].startswith("2_27-11-2026_GJ01DS0858_TPA0134"), f"Should NOT reuse 1_ folder: {m2}"

        # 2. Ingest #1 then #2: active pointer MUST stay on #1 while #1 is uncompleted!
        f1_dir = os.path.join(tmpdir, m1["attachment_folder"])
        f2_dir = os.path.join(tmpdir, m2["attachment_folder"])
        os.makedirs(f1_dir, exist_ok=True)
        os.makedirs(f2_dir, exist_ok=True)
        pdf1 = os.path.join(f1_dir, "Policy_44.pdf")
        pdf2 = os.path.join(f2_dir, "Policy_46.pdf")
        shutil.copyfile(p_digit, pdf1)
        shutil.copyfile(p_digit, pdf2)

        ing1 = client.post("/api/case/ingest-download", json={
            "session_id": sid,
            "file_path": pdf1,
            "folder": m1["attachment_folder"],
            "subject": "GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD=PETROL/SCOOTER",
            "mail_date": "Fri, Nov 27, 2026, 6:06 PM",
            "thread_id": "shared-inbox-dom-id",
        }).get_json()
        assert ing1["ok"] and ing1["record"]["case_seq"] == 1
        fid1 = ing1["file_id"]
        # Give #1 a distinct policy number so lookup tests cleanly
        session_manager.sessions[sid]["files"][fid1]["fields"]["policy_no"] = "POL-CASE-001"

        ing2 = client.post("/api/case/ingest-download", json={
            "session_id": sid,
            "file_path": pdf2,
            "folder": m2["attachment_folder"],
            "subject": "GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW",
            "mail_date": "Fri, Nov 27, 2026, 6:15 PM",
            "thread_id": "shared-inbox-dom-id",
        }).get_json()
        assert ing2["ok"] and ing2["record"]["case_seq"] == 2, f"Expected #2, got {ing2['record'].get('case_seq')}"
        fid2 = ing2["file_id"]
        session_manager.sessions[sid]["files"][fid2]["fields"]["policy_no"] = "POL-CASE-002"
        assert ing2["active_file_id"] == fid1, f"Adding #2 must keep active=#1 while #1 incomplete! Got {ing2['active_file_id']}"

        act = client.get("/api/case/active").get_json()
        assert act["file_id"] == fid1 and act["case_seq"] == 1

        # 3. Complete #1 by saving Unique ID -> must mark #1 completed and auto-advance active to #2!
        uid_res = client.post("/api/case/unique-id", json={
            "file_id": fid1,
            "session_id": sid,
            "policy_no": "POL-CASE-001",
            "unique_id": "99887766",
        }).get_json()
        assert uid_res["ok"] and uid_res["completed"] is True and uid_res["completed_seq"] == 1
        assert uid_res["next_active_file_id"] == fid2 and uid_res["next_case_seq"] == 2
        assert "#1 Completed" in uid_res["status_message"]

        act_after = client.get("/api/case/active").get_json()
        assert act_after["file_id"] == fid2 and act_after["case_seq"] == 2

    print("  ✓ Unique #1/#2 sequence protection & #1 Completed -> #2 Auto-Advance verified!")


def test_dedup_ingest_and_single_master_excel():
    print("[9/9] Testing Download Deduplication (2->2, not 4) & Single Master Excel Sync...")
    from session_manager import session_manager
    from excel_writer import AutomatedExcelWriter
    import app as app_mod

    client = app.test_client()

    with tempfile.TemporaryDirectory() as tmpdir:
        p_digit = _get_or_make_sample_digit_pdf(tmpdir)
        fresh_sess = session_manager.get_or_create_session(None)
        sid = fresh_sess["session_id"]
        session_manager.pending_mails.clear()

        f1_dir = os.path.join(tmpdir, "1_28-11-2026_GJ01YP6122_TPA0002")
        f2_dir = os.path.join(tmpdir, "2_28-11-2026_GJ01DS0858_TPA0134")
        os.makedirs(f1_dir, exist_ok=True)
        os.makedirs(f2_dir, exist_ok=True)
        p1 = os.path.join(f1_dir, "Policy_44.pdf")
        p1_dup = os.path.join(f1_dir, "Policy_44_1.pdf")
        p2 = os.path.join(f2_dir, "Policy_46.pdf")
        shutil.copyfile(p_digit, p1)
        shutil.copyfile(p_digit, p1_dup)
        shutil.copyfile(p_digit, p2)

        r1 = client.post("/api/case/ingest-download", json={
            "session_id": sid,
            "file_path": p1,
            "folder": "1_28-11-2026_GJ01YP6122_TPA0002",
            "subject": "GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD",
            "mail_date": "28/11/2026",
            "thread_id": "t-dedup-1",
        }).get_json()
        r1_dup = client.post("/api/case/ingest-download", json={
            "session_id": sid,
            "file_path": p1_dup,
            "folder": "1_28-11-2026_GJ01YP6122_TPA0002",
            "subject": "GJ01YP6122=TPA0002=FRESH=CO=971=TW=OD",
            "mail_date": "28/11/2026",
            "thread_id": "t-dedup-1",
        }).get_json()
        r2 = client.post("/api/case/ingest-download", json={
            "session_id": sid,
            "file_path": p2,
            "folder": "2_28-11-2026_GJ01DS0858_TPA0134",
            "subject": "GJ01DS0858=TPA0134=FRESH=CO=1,190=TW",
            "mail_date": "28/11/2026",
            "thread_id": "t-dedup-2",
        }).get_json()
        assert r1_dup.get("deduplicated") is True and r1_dup["file_id"] == r1["file_id"]
        assert len(session_manager.sessions[sid]["files"]) == 2, "2 downloads in 2 folders MUST stay 2 records, not 3/4!"
        assert r2["record"]["case_seq"] == 2

        session_manager.sessions[sid]["files"][r1["file_id"]]["fields"]["policy_no"] = "MASTER-POL-001"
        session_manager.sessions[sid]["files"][r2["file_id"]]["fields"]["policy_no"] = "MASTER-POL-002"

        # Isolated Master Excel writer test via /api/settings + /api/excel/sync-session
        orig_writer = app_mod.excel_writer
        try:
            iso_writer = AutomatedExcelWriter()
            iso_writer.data_dir = tmpdir
            iso_writer.backup_dir = os.path.join(tmpdir, "excel_backups")
            iso_writer.session_excel_dir = os.path.join(tmpdir, "session_excels")
            iso_writer.settings_path = os.path.join(tmpdir, "app_settings.json")
            iso_writer.update_settings({
                "excel_mode": "single_master",
                "excel_filename": "SINGLE_MASTER.xlsx",
                "excel_trigger": "manual_and_close",
                "keep_backups": False,
            })
            app_mod.excel_writer = iso_writer

            set_res = client.get(f"/api/settings?session_id={sid}").get_json()
            assert set_res["ok"] and set_res["settings"]["excel_mode"] == "single_master"

            sync_res = client.post("/api/excel/sync-session", json={
                "session_id": sid,
                "close_session": True,
            }).get_json()
            assert sync_res["success"] and sync_res["total_synced"] == 2 and sync_res["inserted_count"] == 2
            assert sync_res["closed_session"] is True
            assert sid not in session_manager.sessions
            master_xlsx = os.path.join(tmpdir, "SINGLE_MASTER.xlsx")
            assert os.path.isfile(master_xlsx)
            assert not os.path.exists(iso_writer.backup_dir), "keep_backups=False must keep strictly 1 Excel file!"

            # New session updates existing MASTER-POL-001 in-place without duplicating rows
            s2 = session_manager.get_or_create_session(None)["session_id"]
            rec_s2 = session_manager.add_file(s2, p1, "Policy_44.pdf", dict(session_manager.sessions.get(s2, {}).get("files", {}).get("", {}) or r1["record"]["fields"]))
            rec_s2["fields"]["policy_no"] = "MASTER-POL-001"
            rec_s2["unique_id"] = "77766655"
            sync2 = client.post("/api/excel/sync-session", json={"session_id": s2, "close_session": False}).get_json()
            assert sync2["updated_count"] == 1 and sync2["inserted_count"] == 0
            xlsx_files = [f for f in os.listdir(tmpdir) if f.endswith(".xlsx")]
            assert xlsx_files == ["SINGLE_MASTER.xlsx"]
        finally:
            app_mod.excel_writer = orig_writer

    print("  ✓ Download deduplication (2->2) & Single Master Excel in-place sync verified!")


def _make_policy_pdf(path, title, policy_no, period_from, period_to, reg_no="GJ18EF5637"):
    lines = [
        "Go Digit General Insurance Limited",
        title,
        f"Policy Number: {policy_no}",
        "Insured Name: TEST VEHICLE OWNER",
        f"Registration No: {reg_no}",
        f"Period of Insurance: From {period_from} To {period_to}",
        "Own Damage Premium: 8000",
        "Third Party Premium: 0",
        "Total Premium: 9440",
        "IDV: 500000",
    ]
    ops = ["BT", "/F1 11 Tf", "50 760 Td"]
    for idx, ln in enumerate(lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            ops.append("0 -16 Td")
        ops.append(f"({esc}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    with open(path, "wb") as f:
        f.write(out)


def test_old_vs_new_policy_mail_body_4w_rules_and_learning():
    print("[10/10] Testing Old vs New Policy Selection, Mail Body 'NO IDEA', 4W Rules & Learning Engine...")
    import time
    from session_manager import session_manager
    client = app.test_client()

    # 1. Mail Body 'NO IDEA' discount parsing
    p_body1 = parse_mail_subject(
        "GJ18EF5637=TPA0018=FRESH=CO=8000=WITH ADDON",
        mail_body="Hi team, please process this policy. We have no idea about discount for this vehicle.",
    )
    assert p_body1["discount"] == "NO IDEA", f"Expected NO IDEA discount, got {p_body1}"

    p_body2 = parse_mail_subject(
        "GJ18EF5637=TPA0018=FRESH=CO=8000=WITH ADDON",
        mail_body="Sir dis no idea, please issue without delay.",
    )
    assert p_body2["discount"] == "NO IDEA", f"Expected NO IDEA for 'dis no idea', got {p_body2}"

    # 2. 4W Package / 4W SA OD combined 1-mail query rule
    base_4w = {
        "client_name": "AMISHKUMAR DAVE", "policy_no": "POL-4W-001", "ins_com": "Liberty General Insurance",
        "prod": "Motor", "sub_product": "Motor - 4w Package", "reg_no": "GJ18EF5637",
        "make": "MAHINDRA & MAHINDRA", "model": "XUV 700", "mfg_year": "2024", "sum_idv": "1850000",
        "start_date": "01/12/2026", "expiry": "30/11/2027", "od": "8000", "tp": "3000",
        "net_amount": "11000", "total_pre": "12980", "comm_pre": "8000",
    }
    v_both = validate_case({**base_4w, "discount": "", "office_remark": ""}, tpa_code="TPA0018", has_mail=True)
    assert v_both["missing_mail_fields"] == ["Discount %", "With Add-on / Without Add-on"], v_both
    assert v_both["missing_query"] == "Please confirm Discount % and With Add-on or Without Add-on?", v_both

    v_disc = validate_case({**base_4w, "discount": "", "office_remark": "WITH ADD ON"}, tpa_code="TPA0018", has_mail=True)
    assert v_disc["missing_query"] == "Please confirm Discount %?", v_disc

    v_addon = validate_case({**base_4w, "sub_product": "Motor - 4w SA OD", "discount": "85%", "office_remark": ""}, tpa_code="TPA0018", has_mail=True)
    assert v_addon["missing_query"] == "Please confirm With Add-on or Without Add-on?", v_addon

    v_no_idea_ok = validate_case({**base_4w, "discount": "NO IDEA", "office_remark": "WITH ADD-ON"}, tpa_code="TPA0018", has_mail=True)
    assert v_no_idea_ok["missing_query"] == "", f"'NO IDEA' + WITH ADD-ON must pass: {v_no_idea_ok}"

    # 3. Old vs New Policy PDF scoring + sequential download auto-upgrade
    with isolated_excel_env() as (tmpdir, _):
        old_pdf = os.path.join(tmpdir, "previous_policy.pdf")
        new_pdf = os.path.join(tmpdir, "current_policy.pdf")
        _make_policy_pdf(old_pdf, "Motor Policy Schedule Old", "OLD-2025-111", "28/11/2025", "27/11/2026")
        _make_policy_pdf(new_pdf, "Motor Policy Schedule Current", "NEW-2026-222", "28/11/2026", "27/11/2027")

        best, ranked = select_policy_pdf([old_pdf, new_pdf], mail_parsed=p_body1)
        assert best == new_pdf, f"Expected newer 2027 policy to beat 2026 expiring policy, got {ranked}"

        # End-to-end via Flask ingest-download: old downloads first, then new downloads into same folder
        fresh_sess = session_manager.get_or_create_session(None)
        sid = fresh_sess["session_id"]
        session_manager.pending_mails.clear()
        case_dir = os.path.join(tmpdir, "1_28-11-2026_GJ18EF5637_TPA0018")
        os.makedirs(case_dir, exist_ok=True)
        d_old = os.path.join(case_dir, "policy_old.pdf")
        d_new = os.path.join(case_dir, "policy_new.pdf")
        _make_policy_pdf(d_old, "Motor Policy Schedule Old", "OLD-2025-111", "28/11/2025", "27/11/2026")
        time.sleep(0.02)

        subj = "GJ18EF5637=TPA0018=FRESH=CO=8000"
        m = client.post("/api/case/from-mail", json={
            "subject": subj,
            "mail_body": "dis no idea",
            "mail_date": "Sat, Nov 28, 2026, 10:00 AM",
            "thread_id": "thr-old-new-1",
            "attachment_folder": "1_28-11-2026_GJ18EF5637_TPA0018",
        }).get_json()
        assert m["mail_parsed"]["discount"] == "NO IDEA"

        r1 = client.post("/api/case/ingest-download", json={
            "session_id": sid, "file_path": d_old,
            "folder": "1_28-11-2026_GJ18EF5637_TPA0018",
            "subject": subj, "mail_body": "dis no idea", "thread_id": "thr-old-new-1",
        }).get_json()
        assert r1["selected_pdf"] == "policy_old.pdf"

        _make_policy_pdf(d_new, "Motor Policy Schedule New", "NEW-2026-222", "28/11/2026", "27/11/2027")
        r2 = client.post("/api/case/ingest-download", json={
            "session_id": sid, "file_path": d_new,
            "folder": "1_28-11-2026_GJ18EF5637_TPA0018",
            "subject": subj, "mail_body": "dis no idea", "thread_id": "thr-old-new-1",
        }).get_json()
        assert r2["selected_pdf"] == "policy_new.pdf", f"Expected auto-upgrade to new policy PDF, got {r2}"
        assert r2["record"]["fields"]["discount"] == "NO IDEA"
        # Missing With/Without Add-on on 4W -> exposed on /api/case/reply-info for 1-click Gmail reply
        r2["record"]["fields"]["prod"] = "Motor"
        r2["record"]["fields"]["sub_product"] = "Motor - 4w Package"
        session_manager._recompute_record(r2["record"])
        rep = client.get(f"/api/case/reply-info?thread_id=thr-old-new-1").get_json()
        assert rep["missing_query"] == "Please confirm With Add-on or Without Add-on?", rep

        # 4. Auto-Correction Learning Engine (edit -> learn -> apply -> toggle -> delete)
        fid = r2["file_id"]
        session_manager.sessions[sid]["files"][fid]["raw_data"]["model"] = "XUV 700 AX 7"
        upd_resp = client.post("/api/field-update", json={"session_id": sid, "file_id": fid, "field": "model", "value": "XUV 700"})
        assert upd_resp.status_code == 200
        rules_res = client.get("/api/learning/rules").get_json()
        assert len(rules_res["rules"]) == 1 and rules_res["rules"][0]["corrected_to"] == "XUV 700", rules_res

        probe = {"ins_com": r2["record"]["fields"].get("ins_com", ""), "model": "XUV 700 AX 7"}
        learning_engine.apply_rules(probe)
        assert probe["model"] == "XUV 700", f"Learning rule failed to auto-apply: {probe}"

        rule_key = rules_res["rules"][0]["key"]
        client.post("/api/learning/rules/toggle", json={"key": rule_key, "enabled": False})
        probe2 = {"ins_com": r2["record"]["fields"].get("ins_com", ""), "model": "XUV 700 AX 7"}
        learning_engine.apply_rules(probe2)
        assert probe2["model"] == "XUV 700 AX 7"

        del_res = client.post("/api/learning/rules/delete", json={"key": rule_key}).get_json()
        assert del_res["ok"] and len(del_res["rules"]) == 0

        # 5. Option A Page 3 Attachment Manifest & Blob Download Endpoints
        rc_jpg = os.path.join(case_dir, "rc_doc.jpg")
        with open(rc_jpg, "wb") as jf:
            jf.write(b"\xff\xd8\xff\xe0FAKEJPG")
        man = client.get(f"/api/case/{fid}/attachments-manifest?session_id={sid}").get_json()
        assert man["ok"] and man["policy_pdf"]["filename"] == "policy_new.pdf", man
        other_names = [x["filename"] for x in man["other_documents"]]
        assert "policy_old.pdf" in other_names and "rc_doc.jpg" in other_names, man

        pol_blob = client.get(f"/api/case/{fid}/attachment-file?session_id={sid}&role=policy&name=policy_new.pdf")
        assert pol_blob.status_code == 200 and pol_blob.data.startswith(b"%PDF-1.4")
        oth_blob = client.get(f"/api/case/{fid}/attachment-file?session_id={sid}&role=other&name=rc_doc.jpg")
        assert oth_blob.status_code == 200 and oth_blob.data.endswith(b"FAKEJPG")
        bad_blob = client.get(f"/api/case/{fid}/attachment-file?session_id={sid}&role=other&name=../app.py")
        assert bad_blob.status_code == 404

    print("  ✓ Old vs New Policy auto-upgrade, 'NO IDEA' mail body, 4W 1-mail query, Learning Engine & Option A endpoints verified!")


def test_mail_fuel_override_single_copy_and_shutdown_cleanup():
    print("[11/11] Testing Mail Fuel Override (DIESEL > Petrol), Zero Duplicate Files & Shutdown Cleanup...")
    from session_manager import session_manager
    client = app.test_client()

    # 1. Mail says DIESEL (or typo DIESAL) while PDF mis-extracted Petrol -> Mail MUST override to Diesel!
    mp = parse_mail_subject("GJ18EF5637=TPA0018=FRESH=CO=9634=Private CaR=OD=DIESEL=LIBERTY=95%")
    fused, _, _, conflicts = fuse_mail_with_fields({"fuel": "Petrol", "prod": "Motor", "sub_product": "Motor - 4w SA OD"}, mp)
    assert fused["fuel"] == "Diesel", f"Expected Mail DIESEL to override PDF Petrol, got {fused['fuel']!r}"
    assert any("overridden by Mail" in c for c in conflicts), conflicts

    mp_typo = parse_mail_subject("GJ27BS7887=TPA0856=ICICI=4W=CO=6844=DIESAL=WITHOUT ADDON=FRESH")
    assert mp_typo["fuel_hint"] == "Diesel", f"Expected DIESAL typo to normalize to Diesel, got {mp_typo}"
    assert mp_typo["office_remark"] == "WITH OUT ADD ON", mp_typo
    fused_typo, pt_typo, tpa_typo, _ = fuse_mail_with_fields({"fuel": "Petrol", "prod": "Motor", "sub_product": "Motor - 4w Package"}, mp_typo)
    assert fused_typo["fuel"] == "Diesel" and pt_typo == "Fresh" and tpa_typo == "TPA0856"

    # 1b. Zuno 4W Package TP extraction + Package sub-product + KIRANPUVAR full agent name
    from extract_policy_v2 import _fix_intermediary, get_sub_product, get_premiums
    assert _fix_intermediary("KIRANPUVAR") == "KIRAN GHANSHYAMSINHJI PUVAR"
    zuno_sample_txt = (
        "Zuno General Insurance Ltd\n"
        "Private Car Package Policy (IRDAN159RPMT0005)\n"
        "Intermediary name: KIRANPUVAR\n"
        "Total own damage premium ₹ 5,000.00\n"
        "Package premium (A+B) ₹ 13,367.00\n"
        "Final premium ₹ 15,773.00\n"
    )
    z_amts = get_premiums(zuno_sample_txt, "Zuno General Insurance Ltd", col_text=zuno_sample_txt)
    assert z_amts["od"] == "5000" and z_amts["tp"] == "8367" and z_amts["net"] == "13367", z_amts
    z_sp, z_prod = get_sub_product(zuno_sample_txt, "Zuno General Insurance Ltd", z_amts["od"], z_amts["tp"])
    assert z_sp == "Motor - 4w Package" and z_prod == "Motor", (z_sp, z_prod)

    with isolated_excel_env() as (tmpdir, _):
        # 2. _unpack_zip_safe twice into same folder creates ZERO _1/_2 duplicates
        cdir = os.path.join(tmpdir, "cases", "1_28-11-2026_GJ18_TPA0018")
        os.makedirs(cdir, exist_ok=True)
        p_tmp = os.path.join(tmpdir, "src_policy.pdf")
        _make_policy_pdf(p_tmp, "Motor Policy Schedule", "POL-SINGLE-1", "28/11/2026", "27/11/2027")
        zpath = os.path.join(cdir, "bundle.zip")
        with zipfile.ZipFile(zpath, "w") as z:
            z.write(p_tmp, arcname="Policy (6).pdf")
            z.writestr("PAN.jpg", b"JPG1")

        app_mod._unpack_zip_safe(zpath, cdir)
        app_mod._unpack_zip_safe(zpath, cdir)
        files_in_dir = sorted(f for f in os.listdir(cdir) if f != "bundle.zip")
        assert files_in_dir == ["PAN.jpg", "Policy (6).pdf"], f"Unexpected duplicate files: {files_in_dir}"

        # 3. ingest-download uses single in-place file (zero extra copy in sessions/pdfs or temp_uploads)
        fresh_sess = session_manager.get_or_create_session(None)
        sid = fresh_sess["session_id"]
        res = client.post("/api/case/ingest-download", json={
            "session_id": sid, "file_path": zpath,
            "folder": "1_28-11-2026_GJ18_TPA0018",
            "subject": "GJ18EF5637=TPA0018=FRESH=CO=8000=DIESEL=WITH ADDON",
            "thread_id": "thr-single-copy",
        }).get_json()
        assert res["ok"]
        fid = res["file_id"]
        assert os.listdir(fresh_sess["pdfs_dir"]) == [], "Should NOT duplicate in_place PDF into sessions/pdfs/"
        assert not os.path.exists(os.path.join(app_mod.TEMP_UPLOADS_DIR, f"{fid}.pdf")), "Should NOT duplicate into temp_uploads/"
        pdf_resp = client.get(f"/pdf/{fid}")
        assert pdf_resp.status_code == 200 and pdf_resp.data.startswith(b"%PDF-1.4")

        # 4. Shutdown cleanup clears cases_root, sessions_root & temp_root cleanly
        fake_cases = os.path.join(tmpdir, "cases")
        fake_sess = os.path.join(tmpdir, "sess_root")
        fake_tmp = os.path.join(tmpdir, "tmp_root")
        os.makedirs(os.path.join(fake_sess, "abc"), exist_ok=True)
        os.makedirs(fake_tmp, exist_ok=True)
        with open(os.path.join(fake_tmp, "x.pdf"), "wb") as tf:
            tf.write(b"x")
        app_mod.cleanup_runtime_cases(cases_root=fake_cases, sessions_root=fake_sess, temp_root=fake_tmp)
        assert os.listdir(fake_cases) == [] and os.listdir(fake_sess) == [] and os.listdir(fake_tmp) == []

    print("  ✓ Mail fuel override, zero duplicate files, single-copy PDF serving & shutdown cleanup verified!")


def test_beta_v4_quote_vs_policy_zuno_and_benchmark():
    """[12/12] Quote vs Issued Policy scoring, Zuno 4W OD/Net GST guard & Benchmark engine"""
    print("[12/12] Testing Beta v4 Quote vs Policy, Zuno 17847/26214 fix & Benchmark engine...")
    from policy_selector import select_policy_pdf
    from extract_policy_v2 import get_premiums, reconcile_premiums
    import benchmark_engine as bench_eng

    with isolated_excel_env() as (tmpdir, _):
        # 1. Go Digit Quote vs Issued Policy (DG_20102AGENT_QUOTE vs DG_CCM4WAGENT_TPSCHEDULEHC)
        q_dir = os.path.join(tmpdir, "digit_case")
        os.makedirs(q_dir, exist_ok=True)
        q_pdf = os.path.join(q_dir, "DG_20102AGENT_QUOTE_D311519931_D311519931_1795779804513 (1).pdf")
        pol_pdf = os.path.join(q_dir, "DG_CCM4WAGENT_TPSCHEDULEHC_D311519931_D311519931_1795851797277.pdf")
        _make_policy_pdf(q_pdf, "Motor Insurance Quote Sheet (Valid 7 days)", "D311519931", "28/11/2026", "27/11/2027")
        _make_policy_pdf(pol_pdf, "Certificate of Insurance cum Policy Schedule", "D311519931", "28/11/2026", "27/11/2027")
        sel_path, sel_ranked = select_policy_pdf([q_pdf, pol_pdf])
        assert os.path.basename(sel_path) == os.path.basename(pol_pdf), f"Picked Quote instead of TPSCHEDULEHC policy! Got: {sel_path} ({sel_ranked})"

        # 2. Zuno 4W Package GST/sub-line OD leak fix (gross=30933, tp=8367, noisy sub-line od=2359 -> net=26214, od=17847)
        rec_p = reconcile_premiums("Motor - 4w Package", "Motor", {"od": "2359", "tp": "8367", "net": "30933", "gross": "30933"})
        assert rec_p["net"] == "26214" and rec_p["od"] == "17847" and rec_p["tp"] == "8367" and rec_p["gross"] == "30933", rec_p

        # 3. Benchmark Engine stratified queue + strict MIS comparison + isolated replay
        nov_excel = bench_eng.resolve_default_excel_path()
        if os.path.exists(nov_excel):
            queue, total_in_batch = bench_eng.build_benchmark_queue(
                mode="format_sampler", excel_path=nov_excel, bench_dir=os.path.join(tmpdir, "bench"), skip_cached=True
            )
            assert total_in_batch >= 100 and len(queue) == total_in_batch, (len(queue), total_in_batch)

        # Build a synthetic Policy PDF with pure Python whose extracted values match gt_row, then check comparison + diff
        fake_uid_dir = os.path.join(tmpdir, "bench_cache", "99001")
        os.makedirs(fake_uid_dir, exist_ok=True)
        b_pdf = os.path.join(fake_uid_dir, "policy_99001.pdf")
        lines = [
            "ICICI Lombard General Insurance Company Limited",
            "Private Car Package Policy Certificate cum Schedule",
            "Insured Name: TEST BENCHMARK CLIENT",
            "Policy No: 3001/999001/00/000",
            "Period of Insurance: From 28/11/2026 To 27/11/2027",
            "Registration No: GJ01AB1234",
            "Make / Model: MARUTI / SWIFT PETROL",
            "Year of Manufacture: 2020 CC: 1197",
            "Total IDV: 500000",
            "Total Own Damage Premium (A): 10000",
            "Total Liability Premium (B): 3416",
            "Package Premium (A+B): 13416",
            "Total Payable Premium: 15831",
            "Intermediary Name: JIGNESH KANTILAL PATEL",
        ]
        ops = ["BT", "/F1 11 Tf", "45 760 Td"]
        for idx, ln in enumerate(lines):
            esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if idx > 0:
                ops.append("0 -16 Td")
            ops.append(f"({esc}) Tj")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin1")
        objs = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
            b"4 0 obj << /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream endobj\n",
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        ]
        out_b = bytearray(b"%PDF-1.4\n")
        offs = [0]
        for o in objs:
            offs.append(len(out_b))
            out_b.extend(o)
        xp = len(out_b)
        out_b.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for of in offs[1:]:
            out_b.extend(f"{of:010d} 00000 n \n".encode())
        out_b.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xp}\n%%EOF\n".encode())
        with open(b_pdf, "wb") as bf:
            bf.write(out_b)

        from extract_policy_v2 import extract_all as _extract_all_bench
        ext_synth = _extract_all_bench(b_pdf)
        exp_fields = {k: str(ext_synth.get(k, "") or "") for k, _, _ in bench_eng.PDF_EXCEL_FIELDS}
        gt_ok = {
            "unique_id": "99001", "row_num": 2,
            "ins_com": exp_fields["ins_com"], "prod": exp_fields["prod"], "sub_product": exp_fields["sub_product"],
            "expected": exp_fields,
        }
        fail_log = os.path.join(tmpdir, "failures.jsonl")
        rep_json = os.path.join(tmpdir, "report.json")
        res_pass = bench_eng.compare_extraction_with_excel(b_pdf, gt_ok, log_failure=True, failures_path=fail_log)
        assert res_pass["passed"] and res_pass["matched_count"] == res_pass["total_fields"], res_pass

        gt_bad = {
            "unique_id": "99001", "row_num": 2,
            "ins_com": exp_fields["ins_com"], "prod": exp_fields["prod"], "sub_product": exp_fields["sub_product"],
            "expected": dict(exp_fields, policy_no="3001/WRONG/99", od="12345"),
        }
        res_fail = bench_eng.compare_extraction_with_excel(b_pdf, gt_bad, log_failure=True, failures_path=fail_log)
        assert not res_fail["passed"] and any(m["field"] == "policy_no" for m in res_fail["mismatches"])
        assert os.path.isfile(fail_log)
        summ = bench_eng.summarize_results([res_pass, res_fail], report_path=rep_json)
        assert summ["total_tested"] == 2 and os.path.isfile(rep_json)

        # 4. API benchmark endpoints smoke test (with isolated paths)
        from app import app as flask_app
        client = flask_app.test_client()
        orig_rep, orig_fail, orig_dir = bench_eng.REPORT_JSON_PATH, bench_eng.FAILURES_LOG_PATH, bench_eng.DEFAULT_BENCHMARK_DIR
        try:
            bench_eng.REPORT_JSON_PATH = rep_json
            bench_eng.FAILURES_LOG_PATH = fail_log
            bench_eng.DEFAULT_BENCHMARK_DIR = os.path.join(tmpdir, "bench_cache")
            r_q = client.get("/api/benchmark/queue?mode=format_sampler&limit=3").get_json()
            assert r_q["ok"] and len(r_q["queue"]) <= 3, r_q
            r_sum = client.get("/api/benchmark/summary").get_json()
            assert r_sum["ok"] and "summary" in r_sum
        finally:
            bench_eng.REPORT_JSON_PATH = orig_rep
            bench_eng.FAILURES_LOG_PATH = orig_fail
            bench_eng.DEFAULT_BENCHMARK_DIR = orig_dir

        # 5. Health 0% GST (net = gross = co) + Health Floater Members (Mother/Father/Spouse/Son/Daughter)
        from extract_policy_v2 import extract_health_members
        from comm_rules import compute_comm_pre
        h_nogst = reconcile_premiums("Health - Family ", "Health", {"od": "", "tp": "", "net": "18500", "gross": ""}, text="Health Policy Total Premium 18500 GST NIL")
        h_co, _ = compute_comm_pre("Health - Family ", "Health", h_nogst["od"], h_nogst["tp"], h_nogst["net"])
        assert h_nogst["net"] == "18500" and h_nogst["gross"] == "18500" and h_co == "18500", (h_nogst, h_co)

        floater_txt = (
            "1 | RAJESH SHAH | Self | Male | 42\n"
            "2 | SUNITA SHAH | Wife | Female | 39\n"
            "3 | SURESH SHAH | Father | Male | 68\n"
            "4 | MEERA SHAH | Mother | Female | 64\n"
        )
        mems = extract_health_members(floater_txt)
        rels = {m["name"]: (m["age"], m["relation"]) for m in mems}
        assert rels.get("RAJESH SHAH") == ("42", "Self") and rels.get("SUNITA SHAH") == ("39", "Spouse"), mems
        assert rels.get("SURESH SHAH") == ("68", "Father") and rels.get("MEERA SHAH") == ("64", "Mother"), mems

        # 6. Evening Session Fixes: Tata MediCare, Liberty 24-digit Private Car vs CV, Tata CV Expiry & Learning Engine guard
        from extract_policy_v2 import get_sub_product, get_policy_no, get_intermediary, get_expiry
        from learning_engine import SAFE_LEARN_FIELDS
        assert "sub_product" not in SAFE_LEARN_FIELDS and "make" not in SAFE_LEARN_FIELDS, SAFE_LEARN_FIELDS

        tata_med_txt = (
            "Tata AIG General Insurance Company Limited\nTata AIG MediCare Policy Schedule\n"
            "Hospital Reg. No: HOSP998\nProducer Name: AXAYKUMAR GIRISHBHAI PATEL\n"
        )
        assert get_sub_product(tata_med_txt, "Tata AIG General Insurance Company Limited", "", "") == ("Health - Medicare - Tata", "Health")
        assert get_intermediary(tata_med_txt, "Tata AIG General Insurance Company Limited").upper() == "AXAYKUMAR GIRISHBHAI PATEL"

        lib_24_txt = (
            "Liberty General Insurance Limited\nPrivate Car Package Policy\n"
            "Policy No. 201140020126791209700000\nMake/Model CC/HP/GVW\nKIA CARENS 1493\n"
            "Limitation as to Use: does not cover commercial vehicle or goods carrying\n"
        )
        assert get_policy_no(lib_24_txt, "Liberty General Insurance Limited") == "201140020126791209700000"
        assert get_sub_product(lib_24_txt, "Liberty General Insurance Limited", "10768", "4191", model="CARENS", cc="1493") == ("Motor - 4w Package", "Motor")
        assert reconcile_premiums("Motor - 4w Package", "Motor", {"od": "", "tp": "", "net": "6208", "gross": "17653"})["net"] == "14960"
        assert get_expiry("Period of Insurance\nFrom 29/11/2026\nTo 28/11/2027", "Tata AIG General Insurance Company Limited", start_date="29/11/2026") == "28/11/2027"

        # 7. Cheque Photo Detector + Hard Switch Settings
        from cheque_detector import parse_cheque_ocr_text, has_cheque_filename_or_mail_signal
        chq_txt = (
            "HDFC BANK LTD\nIFSC: HDFC0000123\n"
            "VALID FOR THREE MONTHS FROM THE DATE OF ISSUE\n"
            "PAY RAJESH SHAH OR BEARER\n"
            "RUPEES FIFTEEN THOUSAND ONLY  Rs. 15,000/-\n"
            "15/11/2026\n482910 380240002"
        )
        parsed_chq = parse_cheque_ocr_text(chq_txt)
        assert parsed_chq["is_cheque"] is True, parsed_chq
        assert parsed_chq["bank_name"] == "HDFC BANK", parsed_chq
        assert parsed_chq["chq_no"] == "482910", parsed_chq
        assert parsed_chq["chq_date"] == "15/11/2026", parsed_chq
        assert parsed_chq["chq_amount"] == "15000", parsed_chq
        assert parse_cheque_ocr_text("GOVERNMENT OF INDIA AADHAAR CARD DOB 12/05/1990")["is_cheque"] is False
        assert has_cheque_filename_or_mail_signal(["aadhaar.jpg", "cheque_photo.jpeg"]) == "cheque_photo.jpeg"

        from excel_writer import excel_writer as ew_mod
        orig_chq_flag = ew_mod.get_settings().get("auto_detect_cheque_ocr", False)
        try:
            r_set = client.post("/api/settings", json={"auto_detect_cheque_ocr": True}).get_json()
            assert r_set["ok"] and r_set["settings"]["auto_detect_cheque_ocr"] is True, r_set
        finally:
            ew_mod.update_settings({"auto_detect_cheque_ocr": orig_chq_flag})

    print("  ✓ Evening fixes, Quote vs Policy, Zuno 4W, Health Floater/0%-GST, Cheque OCR, Benchmark & Flask verified!")


def test_p10_7_precision_fixes():
    print("[13/13] Testing P10.7 precision fixes (Tata OD, SME excl-terrorism, Hero Honda, Bajaj 13113, HDFC CC, GoDigit mfg, ShriRam SFC 407)...")
    from extract_policy_v2 import get_premiums, get_vehicle, extract_all
    from unittest.mock import patch

    # 1. Tata AIG 6-part format with Vehicle Inspection Charges / Total Others Premium (F) -> added to OD
    tata_6p = (
        "Tata AIG General Insurance Company Limited\n"
        "Total Own Damage Premium (D) ₹ 3537.00\n"
        "Total Liability Premium (A) ₹ 4291.00\n"
        "Add: Vehicle Inspection Charges ₹ 450.00\n"
        "Total Others Premium (F) ₹ 450.00\n"
        "Net Premium ₹ 8277.00\n"
        "Total Premium ₹ 9767.00\n"
    )
    tp = get_premiums(tata_6p, "Tata AIG General Insurance Company Limited")
    assert tp["od"] == "3986" and tp["tp"] == "4291" and tp["net"] == "8277", f"Tata 6-part mismatch: {tp}"

    # 1b. Tata AIG 6-part policy with RSA in Others (F) and NO Vehicle Inspection Charges must NOT add RSA into OD (13717)
    tata_rsa_f = (
        "Tata AIG General Insurance Company Limited\n"
        "Total Own Damage Premium (D) ₹ 6848.00\n"
        "Total Liability Premium (A) ₹ 4000.00\n"
        "(Add) Road Side Assistance (TA19) ₹ 116.00\n"
        "Total Others Premium (F) ₹ 116.00\n"
        "Net Premium ₹ 10964.00\n"
        "Total Premium ₹ 12938.00\n"
    )
    tp_rsa = get_premiums(tata_rsa_f, "Tata AIG General Insurance Company Limited")
    assert tp_rsa["od"] == "6848", f"RSA in Others (F) must NOT be added to OD: {tp_rsa}"

    # 2. SME Fire / Dwelling COMM PRE excludes positive Terrorism Premium (ICICI & Bajaj)
    ic_fire = (
        "ICICI Lombard General Insurance Company Limited\n"
        "Policy No. 1021/123456/00/000\n"
        "Standard Fire and Special Perils Policy\n"
        "Premium excluding Terrorism (`) : 948\n"
        "Terrorism Premium (`) : 168\n"
        "Net Premium : 1116\n"
        "Total Premium : 1317\n"
    )
    with patch("extract_policy_v2.extract_bbox_pages", return_value=[]), \
         patch("extract_policy_v2.extract_text", return_value=ic_fire):
        r_ic = extract_all("dummy_ic_fire.pdf")
    assert r_ic["comm_pre"] == "948", f"Expected ICICI Fire comm_pre=948, got {r_ic['comm_pre']}"

    bj_fire = (
        "Bajaj General Insurance Company Limited\n"
        "Flexi Commercial Property Guard\n"
        "Standard Fire and Special Perils\n"
        "Total Fire Premium 1484/-\n"
        "Total Terrorism Premium 350/-\n"
        "Net Premium 1834/-\n"
        "Total Premium 2164/-\n"
    )
    with patch("extract_policy_v2.extract_bbox_pages", return_value=[]), \
         patch("extract_policy_v2.extract_text", return_value=bj_fire):
        r_bj = extract_all("dummy_bj_fire.pdf")
    assert r_bj["comm_pre"] == "1484", f"Expected Bajaj Fire comm_pre=1484, got {r_bj['comm_pre']}"

    ic_fire_zero = ic_fire.replace("Terrorism Premium (`) : 168", "Terrorism Premium (`) : 0").replace("Net Premium : 1116", "Net Premium : 948")
    with patch("extract_policy_v2.extract_bbox_pages", return_value=[]), \
         patch("extract_policy_v2.extract_text", return_value=ic_fire_zero):
        r_ic0 = extract_all("dummy_ic_fire_0.pdf")
    assert r_ic0["comm_pre"] == r_ic0["net_amount"], f"Zero-terrorism Fire must keep comm_pre==net: {r_ic0}"

    # 3. HERO HONDA preserved (13337), bare HERO / Tata header HERO -> HERO MOTOCORP (13489)
    mk_hh, _, _, _, _ = get_vehicle("Vehicle Make / Model HERO HONDA / SPLENDOR PLUS\n", "ICICI Lombard General Insurance Company Limited")
    assert mk_hh == "HERO HONDA", f"Expected HERO HONDA, got {mk_hh}"
    mk_h, _, _, _, _ = get_vehicle("Make / Model / Variant HERO / SPLENDOR / PLUS\n", "Tata AIG General Insurance Company Limited")
    assert mk_h == "HERO MOTOCORP", f"Expected HERO MOTOCORP, got {mk_h}"
    mk_h_hdr, _, _, _, _ = get_vehicle(
        "Make / Model / Variant   HERO\n3. Vehicle Details: HERO HONDA / SPLENDOR PLUS DRUM\n",
        "Tata AIG General Insurance Company Limited",
    )
    assert mk_h_hdr == "HERO MOTOCORP", f"Expected HERO MOTOCORP when header says HERO, got {mk_h_hdr}"

    # 4. Bajaj 2W wrapped table (13113)
    bj_wrap = "TWO-WHEELERPACKAGEPOLICYSCHEDULE\nME4JC446EA82 HONDA-AC- STD(109\n42864 TIVA CC)\n"
    mk_bw, md_bw, _, _, _ = get_vehicle(bj_wrap, "Bajaj General Insurance Company Limited")
    assert mk_bw == "HONDA" and md_bw == "ACTIVA", f"Expected HONDA/ACTIVA, got {mk_bw}/{md_bw}"

    # 5. HDFC Ergo multiline Cubic Capacity (13126)
    hd_txt = "Cubic Capacity     Customer Id 100511373428\n              1482 Seats 6\n"
    _, _, _, cc_hd, _ = get_vehicle(hd_txt, "HDFC ERGO General Insurance Company Limited")
    assert cc_hd == "1482", f"Expected CC=1482, got {cc_hd}"

    # 6. Go Digit Year of Regn./ 2018/-- Mfg Year (13177)
    dg_txt = "Year of Regn./ 2018/--\nManufacturing\n"
    _, _, _, _, mfg_dg = get_vehicle(dg_txt, "Go Digit General Insurance Limited")
    assert mfg_dg == "2018", f"Expected mfg=2018, got {mfg_dg}"

    # 7. Shri Ram CV wrapped SFC 407 model (13509)
    sr_txt = "TATA MOTORS - SFC HIGH DECK\n8206 & MAT455041D8D10560 407/31 EX TWIN BODY / DIESEL 2013\n"
    _, md_sr, _, _, _ = get_vehicle(sr_txt, "Shriram General Insurance Company Limited")
    assert md_sr == "SFC 407", f"Expected SFC 407, got {md_sr}"

    print("  ✓ All 7 P10.7 precision extraction fixes verified!")


def test_p10_8_cng_fuel_preservation():
    print("[14/14] Testing P10.8 4W CNG fuel preservation (Excel CNG, Portal Petrol+CNG)...")
    from extract_policy_v2 import extract_all
    from session_manager import session_manager
    from unittest.mock import patch

    usgi_cng = (
        "Universal Sompo General Insurance Company Limited\n"
        "Private Car Package Policy\n"
        "GJ27DH3648 G12BN884542 MARUTI 1197 2020 CNG MUV 5\n"
        "Add: Bi-fuel/CNG/LPG Kit (IMT25) 60\n"
        "OWN DAMAGE PREMIUM (A) 2113\n"
        "TOTAL OWN DAMAGE PREMIUM 2113\n"
    )
    with patch("extract_policy_v2.extract_bbox_pages", return_value=[]), \
         patch("extract_policy_v2.extract_text", return_value=usgi_cng):
        res = extract_all("dummy_usgi_cng.pdf")
    assert res["fuel"] == "CNG", f"Expected fuel='CNG', got {res['fuel']!r}"
    assert res["portal_fuel"] == "Petrol+CNG", f"Expected portal_fuel='Petrol+CNG', got {res['portal_fuel']!r}"

    rec = {
        "policy_type": "Fresh",
        "tpa_code": "",
        "fields": {
            "prod": "Motor",
            "sub_product": "Motor - 4w Package",
            "fuel": "CNG",
            "portal_fuel": "",
            "od": "2113",
            "tp": "3416",
            "net_amount": "5529",
            "total_pre": "6524",
            "ins_com": "Universal Sompo General Insurance Company Limited",
        },
        "mail_parsed": {},
    }
    session_manager._recompute_record(rec)
    assert rec["fields"]["fuel"] == "CNG", f"Session sync overwrote fuel: {rec['fields']}"
    assert rec["fields"]["portal_fuel"] == "Petrol+CNG", f"Session sync missed portal_fuel: {rec['fields']}"
    print("  ✓ 4W CNG preserved for Excel with portal_fuel='Petrol+CNG'!")


if __name__ == "__main__":
    print("=" * 60)
    print("  RUNNING BETA v4 PRO ACCURACY & WORKFLOW TEST SUITE")
    print("=" * 60)
    real_excel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "AUTO_INWARD_SHEET.xlsx")
    orig_mtime = os.path.getmtime(real_excel) if os.path.exists(real_excel) else None
    test_mail_parser()
    test_comm_rules()
    test_validator()
    test_real_pdfs()
    test_excel_writer()
    test_extension_api_roundtrip()
    test_zip_policy_selection_and_ingest()
    test_sequence_uniqueness_and_smart_advance()
    test_dedup_ingest_and_single_master_excel()
    test_old_vs_new_policy_mail_body_4w_rules_and_learning()
    test_mail_fuel_override_single_copy_and_shutdown_cleanup()
    test_beta_v4_quote_vs_policy_zuno_and_benchmark()
    test_p10_7_precision_fixes()
    test_p10_8_cng_fuel_preservation()
    if orig_mtime is not None:
        assert os.path.getmtime(real_excel) == orig_mtime, "Tests must NEVER modify real data/AUTO_INWARD_SHEET.xlsx!"
    print("\nALL 14 ACCURACY TEST SUITES PASSED!")
