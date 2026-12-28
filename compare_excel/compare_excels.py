#!/usr/bin/env python3
"""
compare_excels.py - Compare two Excel workbooks (Old vs New) and generate
a detailed mismatch/change report (.xlsx + .txt) inside compare_excel/reports/.
"""

import glob
import os
import re
import sys
from collections import Counter
from datetime import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BASE_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
from core.day_end_verifier import parse_html_xls

OLD_DIR = os.path.join(BASE_DIR, "old")
NEW_DIR = os.path.join(BASE_DIR, "new")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")


def _norm_cell(val):
    """Normalize cell values so date/float formatting noise doesn't cause false diffs."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y")
    if isinstance(val, bool):
        return str(val).upper()
    if isinstance(val, (int, float)):
        if float(val).is_integer():
            return str(int(val))
        return f"{float(val):.2f}".rstrip("0").rstrip(".")
    s = re.sub(r"\s+", " ", str(val)).strip()
    if re.fullmatch(r"\d+\.0+", s):
        return s.split(".")[0]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%d/%m/%Y")
        except Exception:
            pass
    return s


def _col_letter(idx_1based):
    res = ""
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _discover_excels(folder, skip_reports=False):
    skip_prefixes = ("~$", "COMPARE_REPORT_") if skip_reports else ("~$",)
    files = glob.glob(os.path.join(folder, "*.xlsx")) + glob.glob(os.path.join(folder, "*.xls"))
    return sorted(
        [p for p in files if not os.path.basename(p).startswith(skip_prefixes)],
        key=os.path.getmtime,
    )


def _find_two_excels():
    """Auto-discover Old and New Excel files (.xlsx or HTML .xls) from old/ & new/ or compare_excel/."""
    old_cands = _discover_excels(OLD_DIR)
    new_cands = _discover_excels(NEW_DIR)
    if old_cands and new_cands:
        return old_cands[-1], new_cands[-1]

    direct = _discover_excels(BASE_DIR, skip_reports=True)
    if len(direct) >= 2:
        return direct[0], direct[1]
    return None, None


def _pick_dict_val(row_dict, candidates, exclude_terms=()):
    for cand in candidates:
        c_low = cand.lower()
        for k, v in row_dict.items():
            kl = str(k).lower()
            if exclude_terms and any(ex in kl for ex in exclude_terms):
                continue
            if c_low in kl and str(v or "").strip():
                return _norm_cell(v)
    return ""


def _load_sheet_rows(wb_path, sheet_name=None):
    if wb_path.lower().endswith(".xls"):
        rows = parse_html_xls(wb_path)
        if not rows:
            return "HTML_XLS", [], []
        headers = list(rows[0].keys())
        records = []
        for r_idx, row_dict in enumerate(rows, start=2):
            vals = [row_dict.get(h, "") for h in headers]
            if not any(v is not None and str(v).strip() != "" for v in vals):
                continue
            uid = _pick_dict_val(row_dict, ("unique id", "unique_id", "uid", "control no", "inward id"))
            if not uid and len(vals) > 1:
                cand_uid = _norm_cell(vals[1])
                if cand_uid.isdigit():
                    uid = cand_uid
            pol = _pick_dict_val(
                row_dict,
                ("policy no", "policy_no", "pol no", "policy number", "pol. no"),
                exclude_terms=("type", "expiry", "start", "issue", "date"),
            )
            if not pol and len(vals) > 36:
                pol = _norm_cell(vals[36])
            client = _pick_dict_val(row_dict, ("client", "insured"))
            if not client and len(vals) > 7:
                client = _norm_cell(vals[7])
            if uid and uid.isdigit():
                key = f"UID:{uid}"
            elif pol:
                key = f"POL:{pol.upper()}"
            else:
                key = f"ROW:{r_idx}"
            records.append({
                "row_num": r_idx,
                "key": key,
                "uid": uid,
                "pol": pol,
                "client": client,
                "vals": vals,
            })
        return "HTML_XLS", headers, records

    wb = openpyxl.load_workbook(wb_path, data_only=True, read_only=True)
    sname = sheet_name if (sheet_name and sheet_name in wb.sheetnames) else ("MIS" if "MIS" in wb.sheetnames else wb.sheetnames[0])
    ws = wb[sname]
    all_rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not all_rows:
        return sname, [], []

    headers = [str(h).strip() if h is not None else f"Col_{i+1}" for i, h in enumerate(all_rows[0])]
    records = []
    for r_idx, raw in enumerate(all_rows[1:], start=2):
        vals = list(raw)
        if not any(v is not None and str(v).strip() != "" for v in vals):
            continue
        # Match key priority: Unique ID (Col B) -> Policy No (Col AK if exists) -> Row index
        uid = _norm_cell(vals[1]) if len(vals) > 1 else ""
        pol = _norm_cell(vals[36]) if len(vals) > 36 else ""
        client = _norm_cell(vals[7]) if len(vals) > 7 else ""
        if uid and uid.isdigit():
            key = f"UID:{uid}"
        elif pol:
            key = f"POL:{pol.upper()}"
        else:
            key = f"ROW:{r_idx}"
        records.append({
            "row_num": r_idx,
            "key": key,
            "uid": uid,
            "pol": pol,
            "client": client,
            "vals": vals,
        })
    return sname, headers, records


def compare_workbooks(old_path, new_path):
    os.makedirs(REPORTS_DIR, exist_ok=True)
    sname_old, h_old, rec_old = _load_sheet_rows(old_path)
    sname_new, h_new, rec_new = _load_sheet_rows(new_path, sheet_name=sname_old)

    max_cols = max(len(h_old), len(h_new))
    headers = []
    for i in range(max_cols):
        h1 = h_old[i] if i < len(h_old) else ""
        h2 = h_new[i] if i < len(h_new) else ""
        headers.append(h2 or h1 or f"Col_{i+1}")

    old_map = {}
    dup_old = 0
    for r in rec_old:
        k = r["key"]
        if k in old_map:
            dup_old += 1
            k = f"{k}#DUP{r['row_num']}"
        old_map[k] = r

    new_map = {}
    dup_new = 0
    for r in rec_new:
        k = r["key"]
        if k in new_map:
            dup_new += 1
            k = f"{k}#DUP{r['row_num']}"
        new_map[k] = r

    mismatches = []
    added_or_deleted = []
    col_counts = Counter()
    matched_rows = 0

    for k, r_old in old_map.items():
        if k not in new_map:
            added_or_deleted.append({
                "status": "MISSING_IN_NEW",
                "key": k,
                "row_old": r_old["row_num"],
                "row_new": "",
                "uid": r_old["uid"],
                "client": r_old["client"],
                "policy_no": r_old["pol"],
            })
            continue

        matched_rows += 1
        r_new = new_map[k]
        for ci in range(max_cols):
            v1 = _norm_cell(r_old["vals"][ci] if ci < len(r_old["vals"]) else "")
            v2 = _norm_cell(r_new["vals"][ci] if ci < len(r_new["vals"]) else "")
            if v1 != v2:
                col_lbl = f"{_col_letter(ci+1)} ({headers[ci]})"
                col_counts[col_lbl] += 1
                mismatches.append({
                    "uid": r_new["uid"] or r_old["uid"],
                    "row_old": r_old["row_num"],
                    "row_new": r_new["row_num"],
                    "client": r_new["client"] or r_old["client"],
                    "policy_no": r_new["pol"] or r_old["pol"],
                    "column": col_lbl,
                    "old_val": v1,
                    "new_val": v2,
                })

    for k, r_new in new_map.items():
        if k not in old_map:
            added_or_deleted.append({
                "status": "ADDED_IN_NEW",
                "key": k,
                "row_old": "",
                "row_new": r_new["row_num"],
                "uid": r_new["uid"],
                "client": r_new["client"],
                "policy_no": r_new["pol"],
            })

    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out_xlsx = os.path.join(REPORTS_DIR, f"COMPARE_REPORT_{ts}.xlsx")
    out_txt = os.path.join(REPORTS_DIR, f"COMPARE_REPORT_{ts}.txt")

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    hdr_font = Font(bold=True, color="FFFFFF")
    hdr_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")

    summary_rows = [
        ("Old Excel File", os.path.basename(old_path)),
        ("New Excel File", os.path.basename(new_path)),
        ("Sheet Compared", f"{sname_old} vs {sname_new}"),
        ("Old Total Rows", len(rec_old)),
        ("New Total Rows", len(rec_new)),
        ("Matched Rows", matched_rows),
        ("Total Field Mismatches", len(mismatches)),
        ("Added / Missing Rows", len(added_or_deleted)),
        ("Duplicate Keys (Old / New)", f"{dup_old} / {dup_new}"),
    ]
    ws_sum.append(["Metric", "Value"])
    for cell in ws_sum[1]:
        cell.font = hdr_font
        cell.fill = hdr_fill
    for m in summary_rows:
        ws_sum.append(list(m))
    ws_sum.append([])
    ws_sum.append(["Top Changed Columns", "Mismatch Count"])
    for c_name, c_cnt in col_counts.most_common():
        ws_sum.append([c_name, c_cnt])
    ws_sum.column_dimensions["A"].width = 36
    ws_sum.column_dimensions["B"].width = 44

    ws_diff = wb.create_sheet("Mismatches_And_Changes")
    ws_diff.append(["Unique ID", "Old Row", "New Row", "Client Name", "Policy No", "Column", "Old Value", "New Value"])
    for cell in ws_diff[1]:
        cell.font = hdr_font
        cell.fill = hdr_fill
    for m in mismatches:
        ws_diff.append([m["uid"], m["row_old"], m["row_new"], m["client"], m["policy_no"], m["column"], m["old_val"], m["new_val"]])
    for col_l, w in [("A", 12), ("B", 10), ("C", 10), ("D", 28), ("E", 26), ("F", 26), ("G", 28), ("H", 28)]:
        ws_diff.column_dimensions[col_l].width = w

    ws_rows = wb.create_sheet("Added_Or_Deleted_Rows")
    ws_rows.append(["Status", "Match Key", "Old Row", "New Row", "Unique ID", "Client Name", "Policy No"])
    for cell in ws_rows[1]:
        cell.font = hdr_font
        cell.fill = hdr_fill
    for a in added_or_deleted:
        ws_rows.append([a["status"], a["key"], a["row_old"], a["row_new"], a["uid"], a["client"], a["policy_no"]])
    for col_l, w in [("A", 18), ("B", 22), ("C", 10), ("D", 10), ("E", 12), ("F", 28), ("G", 26)]:
        ws_rows.column_dimensions[col_l].width = w

    wb.save(out_xlsx)

    lines = [
        "=" * 64,
        "EXCEL COMPARISON REPORT",
        "=" * 64,
        f"Old File : {old_path}",
        f"New File : {new_path}",
        f"Sheet    : {sname_old} vs {sname_new}",
        f"Old Rows : {len(rec_old)} | New Rows : {len(rec_new)} | Matched : {matched_rows}",
        f"Total Cell Mismatches : {len(mismatches)}",
        f"Added / Missing Rows  : {len(added_or_deleted)}",
        "",
        "Top Changed Columns:",
    ]
    for c_name, c_cnt in col_counts.most_common(15):
        lines.append(f"  - {c_name}: {c_cnt}")
    lines.append("")
    lines.append("First 50 Field Mismatches:")
    for m in mismatches[:50]:
        lines.append(f"  UID {m['uid'] or '?'} (Row {m['row_old']}->{m['row_new']}) | {m['column']}: {m['old_val']!r}  -->  {m['new_val']!r}")
    if added_or_deleted:
        lines.append("")
        lines.append("Added / Missing Rows:")
        for a in added_or_deleted[:50]:
            lines.append(f"  [{a['status']}] {a['key']} | {a['client']} | {a['policy_no']}")

    with open(out_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return out_xlsx, out_txt, len(mismatches), len(added_or_deleted), col_counts


def main():
    os.makedirs(OLD_DIR, exist_ok=True)
    os.makedirs(NEW_DIR, exist_ok=True)
    os.makedirs(REPORTS_DIR, exist_ok=True)

    if len(sys.argv) >= 3:
        old_p, new_p = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    else:
        old_p, new_p = _find_two_excels()

    if not old_p or not new_p or not os.path.isfile(old_p) or not os.path.isfile(new_p):
        print("ERROR: 2 Excel files nahi mili!")
        print(f"  1) Purani Excel ko yaha rakho: {OLD_DIR}/")
        print(f"  2) Nayi Excel ko yaha rakho  : {NEW_DIR}/")
        print("  Ya direct command do: ./run_compare.sh <old.xlsx> <new.xlsx>")
        sys.exit(1)

    out_xlsx, out_txt, n_diff, n_rows, col_counts = compare_workbooks(old_p, new_p)
    print(f"\nCompare Complete!")
    print(f"  Old : {os.path.basename(old_p)}")
    print(f"  New : {os.path.basename(new_p)}")
    print(f"  Field Mismatches : {n_diff}")
    print(f"  Added/Missing    : {n_rows}")
    if col_counts:
        print("  Top Changed Columns:", dict(col_counts.most_common(5)))
    print(f"  Excel Report : {out_xlsx}")
    print(f"  Text Report  : {out_txt}")


if __name__ == "__main__":
    main()
