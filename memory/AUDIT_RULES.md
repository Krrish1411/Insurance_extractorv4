# Audit & Verification Baseline — Insurance Extractor Beta v4 Pro (`memory/AUDIT_RULES.md`)

> **Mode:** Fresh Raw-Diff Baseline (Zero Silent Suppression).
> Operator will lock permanent audit tolerances organically after reviewing real discrepancies.

## Core Principles (Non-Negotiable)
1. **PDF Is Supreme Ground Truth ("PDF = God"):** Never assume `extractor_out`, `MIS Excel`, or `PutUpRegister.xls` is right when a discrepancy exists. Always inspect the actual PDF text (and render/read the PDF visually if text extraction is weak or scanned) before assigning blame.
2. **Zero Silent Suppression:** Report every genuine field discrepancy transparently so the operator can inspect and decide manually. Do not silently hide numeric, NCB, fuel, or expiry differences under assumed tolerances.
3. **4-Way Blame Classification:** Every genuine discrepancy must be classified strictly against the PDF into one of:
   - `EXTRACTOR_BUG` — PDF matches Excel/Portal (or clearly states value X), but Extractor output differs.
   - `EXCEL_ERROR` — PDF and Extractor match, but MIS Excel differs.
   - `PORTAL_MISMATCH` — PDF and Extractor match, but MineInsu `PutUpRegister.xls` differs.
   - `SPECIAL_OR_PDF_OMITS` — Field is genuinely absent in the PDF (e.g., EV CC, blank `--` Mfg Year, Mail-only field when `skip_mail_check` is set, Endorsement, or Cancelled policy).
4. **Gmail Subject Hygiene:** Display Gmail Subject columns/links only on rows where Gmail context is actually relevant (Mail-derived fields or Mail conflicts).
