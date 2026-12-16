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

    def load(self, excel_path=None):
        """Load agent records and reference dropdowns from the Excel workbook."""
        if excel_path:
            self.excel_path = excel_path
        if not self.excel_path or not os.path.exists(self.excel_path):
            print(f"[AgentDB] Warning: {self.excel_path} not found.")
            return

        try:
            wb = openpyxl.load_workbook(self.excel_path, data_only=True)
            self.agents = {}

            if "AGENT DETAILS" in wb.sheetnames:
                sheet = wb["AGENT DETAILS"]
                for r in range(2, sheet.max_row + 1):
                    code = sheet.cell(r, 3).value
                    if not code:
                        continue
                    clean_code = str(code).strip().upper()
                    name = str(sheet.cell(r, 2).value or "").strip()
                    sm = str(sheet.cell(r, 4).value or "").strip()
                    phone_raw = sheet.cell(r, 5).value
                    phone = str(phone_raw).strip() if phone_raw is not None else ""
                    if phone.endswith(".0"):
                        phone = phone[:-2]

                    email_raw = sheet.cell(r, 6).value
                    email = str(email_raw).strip() if email_raw is not None else ""

                    self.agents[clean_code] = {
                        "code": clean_code,
                        "name": name,
                        "sm": sm,
                        "phone": phone,
                        "email": email,
                    }

            if "Other" in wb.sheetnames:
                self._load_other_lists(wb["Other"])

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
