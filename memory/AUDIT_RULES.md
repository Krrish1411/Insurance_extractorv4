# Locked Audit & Verification Rules — Insurance Extractor Beta v4 Pro (`memory/AUDIT_RULES.md`)

> **Purpose:** Single source of truth for auditing Excel MIS, MineInsu Register (`PutUpRegister.xls`), Policy PDFs, and Gmail Subjects — and preventing false positives in AI Audit and Extractor upgrades.

## 1. Financial & Math Tolerances
1. **General Rounding Tolerance (`₹5`):** Any difference `<= ₹5` across `OD`, `TP`, `Net`, `Total`, `COMM PRE`, or `Mail CO` is **CLEAN**.
2. **Excel `OD + TP == Net` Tolerance (`<= ₹200`):** Flag as error ONLY when `abs((OD + TP) - Net) > ₹200`.
3. **3W & Commercial (GCV / PCV / Misc-D) Portal GST Exception:** Ignore MineInsu Portal `GST` / `Total` mismatches on 3W and Commercial policies when `OD`, `TP`, and `Net` match Excel/PDF.
4. **15 December 2026 Cutoff Rule (Tata AIG `Others (D)`):**
   - Login Date `<= 15/12/2026`: `Others (D)` in TP is **CLEAN** when Excel + Portal + Mail CO match.
   - Login Date `>= 16/12/2026`: `Others (D)` belongs in **OD**.

## 2. NCB Rules
1. **Integer `0` Is NOT Blank:** Always check `val is None or str(val).strip() == ""` (never `val or ""`).
2. **Package-Only NCB Zero Rule:** Flag blank NCB in Excel ONLY on Motor/Commercial **Package** policies. Blank NCB on `SA TP`, `SA OD`, `Health`, `Travel`, `SME`, or `PA` is **CLEAN**.
3. **Schedule of Premium Only:** Ignore Previous Policy NCB (e.g., Tata AIG) and Commercial "Bonus Discount" (e.g., Chola GCV).

## 3. Fuel Specification Rules (Excel vs MineInsu Portal)
1. **Mail + PDF Specification Only:** Never guess `CNG` from external CNG/LPG kit add-on lines.
2. **Excel Fuel:** `PETROL/CNG` (or Hybrid) mail stays **`Petrol`** in Excel (**CLEAN**). Excel gets `CNG` ONLY when **both** Mail and PDF explicitly specify `CNG`. If PDF is ambiguous, **Mail specification is final**.
3. **MineInsu Portal Fuel:** `PETROL/CNG` mail should be **`Petrol+CNG`** on Portal (`PORTAL_MISMATCH` if Portal only has `Petrol`).

## 4. Product, Cover & Portal Mapping Rules
1. **2W / Bike Flexibility:** `Two Wheeler *` and `Bike *` are both OK. Flag cover mismatch ONLY if **Package vs TP/Liability vs SA OD** disagrees.
2. **MineInsu Closest-Model Dropdown Mapping:** Mapping missing models (e.g., `Grand i10` → `i10`, `330i` → `320d`) to the closest dropdown is **CLEAN**.
3. **Health / Travel & Non-Excel Helpers:** Ignore `health_members` footnotes and non-Excel helper fields (`engine_no`, `chassis_no`, `portal_model`, `intermediary`) in Books audit.

## 5. Pending Policies & Endorsements
1. **Pending / Renewal Notice (`INFO_PENDING_POLICY`):** Blank `Policy No` + blank `Expiry` in Excel is intentional until the final PDF arrives (NOT an error).
2. **Endorsements (`INFO_ENDORSEMENT`):** Policies marked `*E` on Portal or `Endorsement Schedule` in PDF are handled separately (keep as-is, NOT an error).

## 6. HTML Audit Workbench Requirements
- Every actionable row MUST display **Gmail Subject** (plus `📧 Open Mail` link), **1-click Local PDF open**, and inline **Operator Notes + 3-state `⏳ Pending` / `✅ Fixed` / `👍 Accepted`** status saved in `localStorage` with JSON Export/Import.
