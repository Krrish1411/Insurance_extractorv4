#!/usr/bin/env python3
"""
agent_db.py - Agent Database, TPA Lookup & MIS Reference Lists helper.
Loads agent details and dropdown reference lists from the active Inward Sheet
workbook (preferring the latest .xlsx inside data/).
"""

import glob
import os
import re
import openpyxl


def resolve_default_excel_path():
    """Find the newest Excel workbook in data/, or fall back to root workbook."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base_dir, "data")
    if os.path.isdir(data_dir):
        candidates = [
            p for p in glob.glob(os.path.join(data_dir, "*.xlsx"))
            if not os.path.basename(p).startswith(("~$", "AUTO_"))
        ]
        if candidates:
            # Prefer NOV 26 INWARD SHEET (1) (1).xlsx or newest mtime
            candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            return candidates[0]
    fallback = os.path.join(base_dir, "NOV 26 INWARD SHEET.xlsx")
    return fallback


class AgentDatabase:
    def __init__(self, excel_path=None):
        self.excel_path = excel_path or resolve_default_excel_path()
        self.agents = {}
        self.other_lists = {
            "policy_types": [],
            "companies": [],
            "payment_modes": [],
            "tw_types": [],
            "banks": [],
        }
        self.load()

    def _read_agents_from_sheet(self, sheet):
        """Read AGENT DETAILS rows using header-name detection (handles NOV 26 and DEC 26 SUB SM shift)."""
        headers = {}
        for c in range(1, min(sheet.max_column, 12) + 1):
            h = str(sheet.cell(1, c).value or "").strip().lower()
            h = re.sub(r"\s+", " ", h)
            if h:
                headers[h] = c

        def _col(*names, default=None):
            for n in names:
                if n in headers:
                    return headers[n]
            for h, idx in headers.items():
                if any(n in h for n in names):
                    return idx
            return default

        c_name = _col("agent name", default=2)
        c_code = _col("agent code", default=3)
        c_sm = _col("sm name", default=4)
        c_sub_sm = _col("sub sm", default=None)
        c_phone = _col("contact number", "phone", "mobile", default=6 if c_sub_sm else 5)
        c_email = _col("mail id", "email", "mail", default=7 if c_sub_sm else 6)

        parsed = {}
        for r in range(2, sheet.max_row + 1):
            code = sheet.cell(r, c_code).value if c_code else None
            if not code:
                continue
            clean_code = str(code).strip().upper()
            name = str(sheet.cell(r, c_name).value or "").strip() if c_name else ""
            sm = str(sheet.cell(r, c_sm).value or "").strip() if c_sm else ""
            sub_sm = str(sheet.cell(r, c_sub_sm).value or "").strip() if c_sub_sm else ""
            phone_raw = sheet.cell(r, c_phone).value if c_phone else None
            phone = str(phone_raw).strip() if phone_raw is not None else ""
            if phone.endswith(".0"):
                phone = phone[:-2]
            email_raw = sheet.cell(r, c_email).value if c_email else None
            email = re.sub(r"\s+", "", str(email_raw)) if email_raw is not None else ""

            rec = {
                "code": clean_code,
                "name": name,
                "sm": sm,
                "sub_sm": sub_sm,
                "phone": phone,
                "email": email,
            }
            if clean_code in parsed:
                prev = parsed[clean_code]
                if len(rec["name"]) > len(prev["name"]):
                    prev["name"] = rec["name"]
                if not prev["phone"] and rec["phone"]:
                    prev["phone"] = rec["phone"]
                if not prev["email"] and rec["email"]:
                    prev["email"] = rec["email"]
                if not prev["sm"] and rec["sm"]:
                    prev["sm"] = rec["sm"]
                if not prev["sub_sm"] and rec["sub_sm"]:
                    prev["sub_sm"] = rec["sub_sm"]
            else:
                parsed[clean_code] = rec
        return parsed

    def load(self, excel_path=None):
        """Load agent records (newest sheet priority + older data/*.xlsx fallback) and reference dropdowns."""
        if excel_path:
            self.excel_path = excel_path
        if not self.excel_path or not os.path.exists(self.excel_path):
            print(f"[AgentDB] Warning: {self.excel_path} not found.")
            return

        try:
            wb = openpyxl.load_workbook(self.excel_path, data_only=True)
            self.agents = {}

            if "AGENT DETAILS" in wb.sheetnames:
                self.agents = self._read_agents_from_sheet(wb["AGENT DETAILS"])

            if "Other" in wb.sheetnames:
                self._load_other_lists(wb["Other"])
            wb.close()

            # Merge any older TPA codes from sibling non-AUTO workbooks in data/ as fallback
            if not excel_path:
                data_dir = os.path.dirname(os.path.abspath(self.excel_path))
                if os.path.isdir(data_dir):
                    siblings = [
                        p for p in glob.glob(os.path.join(data_dir, "*.xlsx"))
                        if os.path.abspath(p) != os.path.abspath(self.excel_path)
                        and not os.path.basename(p).startswith(("~$", "AUTO_"))
                    ]
                    siblings.sort(key=lambda p: os.path.getmtime(p), reverse=True)
                    for sib in siblings:
                        try:
                            swb = openpyxl.load_workbook(sib, data_only=True, read_only=True)
                            if "AGENT DETAILS" in swb.sheetnames:
                                # read_only worksheet lacks random cell() speed; use standard load only when needed
                                swb.close()
                                swb = openpyxl.load_workbook(sib, data_only=True)
                                older = self._read_agents_from_sheet(swb["AGENT DETAILS"])
                                for k, v in older.items():
                                    if k not in self.agents:
                                        self.agents[k] = v
                            swb.close()
                        except Exception:
                            pass

            print(
                f"[AgentDB] Loaded {len(self.agents)} agents from {os.path.basename(self.excel_path)}"
            )
        except Exception as e:
            print(f"[AgentDB] Error loading agents: {e}")

    def _load_other_lists(self, wso):
        col_a = [str(wso.cell(r, 1).value).strip() for r in range(1, wso.max_row + 1) if wso.cell(r, 1).value]
        policy_types = []
        companies = []
        banks = []
        section = None
        for val in col_a:
            low = val.lower()
            if low == "policy type":
                section = "policy"
                continue
            elif low == "insurance branch":
                section = "branch"
                continue
            elif low == "insurance company name":
                section = "company"
                continue
            elif low in ("bank name", "bank"):
                section = "bank"
                continue

            if section == "policy":
                policy_types.append("Portability" if low == "portabillity" else val)
            elif section == "company":
                if low == "product":
                    section = "product"
                    continue
                if "bank" in low and len(companies) > 10:
                    section = "bank"
                    banks.append(val)
                else:
                    companies.append(val)
            elif section == "bank":
                banks.append(val)

        if policy_types:
            self.other_lists["policy_types"] = policy_types
        if companies:
            self.other_lists["companies"] = companies
        if banks:
            self.other_lists["banks"] = banks

    def get_agent(self, code):
        """Get agent details by TPA code (case-insensitive and tolerant of formatting)."""
        if not code:
            return None
        clean_code = str(code).strip().upper()
        if clean_code in self.agents:
            return self.agents[clean_code]

        collapsed = re.sub(r"[\s\-_]", "", clean_code)
        if collapsed in self.agents:
            return self.agents[collapsed]

        digits = re.sub(r"\D", "", clean_code)
        if digits:
            padded = f"TPA{digits.zfill(4)}"
            if padded in self.agents:
                return self.agents[padded]

        return None

    def search(self, query, limit=10):
        """Search agents by code, name, or SM."""
        if not query:
            return []
        q = query.strip().upper()
        results = []
        for code, info in self.agents.items():
            if q in code or q in info["name"].upper() or q in info["sm"].upper():
                results.append(info)
                if len(results) >= limit:
                    break
        return results

    def list_all(self):
        return list(self.agents.values())


# Global singleton
agent_db = AgentDatabase()

if __name__ == "__main__":
    db = AgentDatabase()
    print("Workbook:", db.excel_path)
    print("Count:", len(db.agents))
    print("Testing TPA0134:", db.get_agent("TPA0134"))
