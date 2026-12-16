# Excel Compare Tool (`compare_excel`)

Ye tool aapki **2 Excel sheets (Purani vs Nayi)** ko row-by-row (**Unique ID** aur **Policy No.** ke hisaab se) compare karta hai aur batata hai ki kaha kya change, mismatch, add, ya delete hua hai.

---

## Files Kaha Rakhni Hain?

Is folder (`compare_excel/`) ke andar 3 folders hain:
1. **`old/`** → Isme apni **purani / reference Excel** (`.xlsx`) rakho.
2. **`new/`** → Isme apni **nayi / updated Excel** (`.xlsx`) rakho.
3. **`reports/`** → Yaha automatically comparison reports save honge.

*(Shortcut: Agar aap chaho to dono `.xlsx` files seedha `compare_excel/` folder me bhi rakh sakte ho — purani date wali file `Old` aur nayi wali `New` mani jayegi.)*

---

## Kaise Run Karna Hai?

Terminal me is folder par aake bas ye command chalao:

```bash
cd /mnt/data1/Coding/insurance_extractor_v4_beta/compare_excel
./run_compare.sh
```

Ya agar kisi bhi folder ki 2 files directly compare karni ho to:

```bash
./run_compare.sh "/path/to/old.xlsx" "/path/to/new.xlsx"
```

---

## Report Me Kya Milega?

`compare_excel/reports/` ke andar 2 files banengi:
1. **`COMPARE_REPORT_<date_time>.xlsx`** — Isme **3 sheets** hongi:
   - **`Summary`**: Total rows, matched rows, total mismatches, aur kaunse columns me sabse zyada changes hue.
   - **`Mismatches_And_Changes`**: Har badli hui cell ki detail (`Unique ID`, `Old Row`, `New Row`, `Client Name`, `Policy No`, `Column`, `Old Value`, `New Value`).
   - **`Added_Or_Deleted_Rows`**: Jo rows sirf nayi sheet me add hui (`ADDED_IN_NEW`) ya nayi sheet se gayab hain (`MISSING_IN_NEW`).
2. **`COMPARE_REPORT_<date_time>.txt`** — Quick text summary jo aap seedha chat ya editor me dekh sakte ho.
