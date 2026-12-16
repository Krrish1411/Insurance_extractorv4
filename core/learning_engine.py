#!/usr/bin/env python3
"""
learning_engine.py - Persistent Auto-Correction Learning Engine.
Turns repeated / confirmed user corrections (from Workstation edits &
data/correction_feedback.jsonl) into reusable deterministic normalization rules
for safe categorical/alias fields (model, make, sub_product, insu_br).
Never generalizes policy-specific values (policy_no, reg_no, dates, premiums).
"""

import json
import os
from datetime import datetime


SAFE_LEARN_FIELDS = {"model", "insu_br"}


class CorrectionLearningEngine:
    def __init__(self, rules_path=None, feedback_path=None):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_dir = os.path.join(base_dir, "data")
        os.makedirs(data_dir, exist_ok=True)
        self.rules_path = rules_path or os.path.join(data_dir, "learned_rules.json")
        self.feedback_path = feedback_path or os.path.join(data_dir, "correction_feedback.jsonl")
        self._data = self._load_or_bootstrap()

    @staticmethod
    def _norm_key(ins_com, field, orig):
        return f"{str(ins_com or '*').strip().lower()}||{str(field).strip().lower()}||{str(orig).strip().upper()}"

    def _load_or_bootstrap(self):
        if os.path.exists(self.rules_path):
            try:
                with open(self.rules_path, "r", encoding="utf-8") as f:
                    obj = json.load(f)
                if isinstance(obj, dict) and isinstance(obj.get("rules"), dict):
                    return obj
            except Exception:
                pass
        data = {"rules": {}}
        if os.path.exists(self.feedback_path):
            try:
                with open(self.feedback_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        self._ingest_entry(data, rec.get("ins_com", ""), rec.get("field", ""), rec.get("extracted", ""), rec.get("corrected_to", ""), save=False)
            except Exception:
                pass
        if data["rules"]:
            self._save_data(data)
        return data

    def _save_data(self, data=None):
        payload = data if data is not None else self._data
        try:
            os.makedirs(os.path.dirname(self.rules_path), exist_ok=True)
            with open(self.rules_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception:
            pass

    def _ingest_entry(self, data, ins_com, field, original, corrected_to, save=True):
        field = str(field or "").strip()
        orig = str(original or "").strip()
        corr = str(corrected_to or "").strip()
        if field not in SAFE_LEARN_FIELDS:
            return None
        if not orig or not corr or orig.lower() in ("pending", "blank", "na", "n/a") or orig == corr:
            return None

        key = self._norm_key(ins_com or "*", field, orig)
        existing = data["rules"].get(key)
        hits = int(existing.get("hits", 0)) + 1 if (existing and existing.get("corrected_to") == corr) else 1
        rule = {
            "key": key,
            "ins_com": str(ins_com or "*").strip(),
            "field": field,
            "original": orig,
            "corrected_to": corr,
            "hits": hits,
            "enabled": True,
            "updated_at": datetime.now().isoformat(),
        }
        data["rules"][key] = rule
        if save:
            self._save_data(data)
        return rule

    def learn_from_edit(self, ins_com, field, original, corrected_to):
        """Learn an alias mapping when user edits a safe categorical field."""
        self._data = self._load_or_bootstrap()
        return self._ingest_entry(self._data, ins_com, field, original, corrected_to, save=True)

    def apply_rules(self, extracted_dict):
        """Apply enabled learned rules to a newly extracted PDF dict in-place."""
        if not isinstance(extracted_dict, dict):
            return extracted_dict
        rules = self._data.get("rules") or {}
        if not rules:
            return extracted_dict
        ins_com = extracted_dict.get("ins_com", "")
        applied = []
        for field in SAFE_LEARN_FIELDS:
            cur = str(extracted_dict.get(field) or "").strip()
            if not cur:
                continue
            for cand_ins in (ins_com, "*"):
                key = self._norm_key(cand_ins, field, cur)
                rule = rules.get(key)
                if rule and rule.get("enabled", True) and rule.get("corrected_to"):
                    extracted_dict[field] = rule["corrected_to"]
                    applied.append(f"{field}: {cur} -> {rule['corrected_to']}")
                    break
        if applied:
            extracted_dict["_learned_applied"] = applied
        return extracted_dict

    def list_rules(self):
        self._data = self._load_or_bootstrap()
        rules = list((self._data.get("rules") or {}).values())
        rules.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
        return rules

    def delete_rule(self, key):
        self._data = self._load_or_bootstrap()
        if key in self._data.get("rules", {}):
            self._data["rules"].pop(key, None)
            self._save_data()
            return True
        return False

    def toggle_rule(self, key, enabled=True):
        self._data = self._load_or_bootstrap()
        rule = self._data.get("rules", {}).get(key)
        if rule:
            rule["enabled"] = bool(enabled)
            self._save_data()
            return rule
        return None


learning_engine = CorrectionLearningEngine()
