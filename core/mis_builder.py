"""MIS Excel row builder (Columns A through AL = 38 columns)."""

BLANK = ""
PENDING = "Pending"


def build_mis_row(d, policy_type="Fresh", agent_code="", vlookup_formula="", office_remark=None, discount=None, quote_blank_excel=False):
    """
    Builds the exact MIS Excel row (Columns A through AL = 38 columns).
    - Col E: Policy Type (Fresh / Renewal / Rollover)
    - Col F: BLANK (user will manually drag formula in Excel)
    - Col G: Agent Code (TPA Code)
    - Col J: 'AHMEDABD'
    - Col R: TW Type
    - Col S: NCB % ('0' for Motor/Commercial Package policies when blank or NO NCB)
    - Col U: Age (for Health) or Discount % (manual for others)
    - Col V: Payment Mode (ONLINE / CHEQUE / CASH)
    - Col W: Bank Name (if Cheque) or CASH
    - Col X: Cheque No
    - Col Y: Cheque Date
    - Col Z: Cheque Amount
    - Col AG: IDV (blank '' for TP policies in Excel; mineinsu.com receives '0')
    - Col AI: Office Remark (manual)
    Engine No and Chassis No are kept in `d` for database server pasting and
    are strictly excluded from the Excel MIS row.
    """
    pol_type = policy_type if policy_type else "Fresh"
    ag_code = agent_code if agent_code else d.get('agent_code', BLANK)
    off_rem = office_remark if office_remark is not None else d.get('office_remark', BLANK)

    if d.get('prod') == 'Health':
        disc_or_age = d.get('age', BLANK)
    else:
        disc_or_age = discount if discount is not None else d.get('discount', BLANK)

    sub_prod = d.get('sub_product', '')
    sum_idv_val = d.get('sum_idv', '')
    if 'tp' in sub_prod.lower():
        sum_idv_val = ""

    ncb_val = d.get('ncb', BLANK)
    if 'tp' in sub_prod.lower():
        ncb_val = BLANK
    elif d.get('prod') in ("Motor", "Commercial") and "package" in sub_prod.lower():
        if not str(ncb_val or "").strip() or str(ncb_val).strip().lower() in ("no ncb", "nil", "na", "n/a", "none", "0", "0%"):
            ncb_val = "0"

    pay_mode = str(d.get('payment_mode') or 'ONLINE').strip().upper()
    if pay_mode == 'CHEQUE':
        bank_val = d.get('bank_name', BLANK)
        chq_no_val = d.get('chq_no', BLANK)
        chq_date_val = d.get('chq_date', BLANK)
        chq_amt_val = str(d.get('chq_amount') or '').strip() or d.get('total_pre', BLANK)
    elif pay_mode == 'CASH':
        bank_val = 'CASH'
        chq_no_val = BLANK
        chq_date_val = BLANK
        chq_amt_val = BLANK
    else:
        bank_val = BLANK
        chq_no_val = BLANK
        chq_date_val = BLANK
        chq_amt_val = BLANK

    return [
        BLANK,                          # A (Col 1)  SR. NO
        BLANK,                          # B (Col 2)  UNIQUE ID
        BLANK,                          # C (Col 3)  MONTH
        BLANK,                          # D (Col 4)  INWARD DATE
        pol_type,                       # E (Col 5)  POLICY TYPE
        BLANK,                          # F (Col 6)  SM NAME (Blank: user manually drags formula)
        ag_code,                        # G (Col 7)  Agent Code
        d.get('client_name', BLANK),    # H (Col 8)  CLIENT NAME
        d.get('ins_com', BLANK),        # I (Col 9)  INS COM
        "AHMEDABD",                     # J (Col 10) INSU BR
        d.get('prod', BLANK),           # K (Col 11) PROD
        sub_prod,                       # L (Col 12) SUB-PRODUCT
        d.get('cc', BLANK),             # M (Col 13) Gvw / CC
        BLANK if d.get('prod') in ('SME', 'Health') else d.get('reg_no', BLANK), # N (Col 14) REG NO
        d.get('make', BLANK),           # O (Col 15) MAKE
        d.get('model', BLANK),          # P (Col 16) MODEL
        d.get('mfg_year', BLANK),       # Q (Col 17) MFG YEAR
        d.get('tw_type', BLANK),        # R (Col 18) TW Type
        ncb_val,                        # S (Col 19) NCB %
        d.get('fuel', BLANK),           # T (Col 20) FUEL
        disc_or_age,                    # U (Col 21) DICOUNT % /AGE
        pay_mode,                       # V (Col 22) PAYMENT MODE
        bank_val,                       # W (Col 23) BANK NAME / CASH
        chq_no_val,                     # X (Col 24) CHQ NO
        chq_date_val,                   # Y (Col 25) CHQ DATE
        chq_amt_val,                    # Z (Col 26) CHQ AMOUNT
        BLANK,                          # AA (Col 27) SHORT CASH/ CHQ.
        d.get('total_pre', BLANK),      # AB (Col 28) TOTAL PRE
        d.get('net_amount', BLANK),     # AC (Col 29) NET AMOUNT
        d.get('tp', BLANK),             # AD (Col 30) Third Party
        d.get('od', BLANK),             # AE (Col 31) OD
        d.get('comm_pre', BLANK),       # AF (Col 32) COMM PRE.
        sum_idv_val,                    # AG (Col 33) SUM INS// IDV
        BLANK,                          # AH (Col 34) Agent Remark
        off_rem,                        # AI (Col 35) Office Remark
        BLANK if quote_blank_excel else d.get('expiry', BLANK),    # AJ (Col 36) POL. EXP DATE
        BLANK if quote_blank_excel else d.get('policy_no', BLANK), # AK (Col 37) POLICY NO.
        d.get('intermediary', BLANK),   # AL (Col 38) AGENCY NAME
    ]
