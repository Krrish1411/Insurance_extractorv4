#!/usr/bin/env python3
"""
cheque_detector.py - Optional background Cheque Photo Detector & Extractor.
- Layer 1: Instant filename & mail signals (zero dependencies).
- Layer 2 (Hard-switchable): Local tesseract OCR on attachment images (.jpg/.jpeg/.png)
  with image downscaling + early-stop on first cheque match.
"""

import os
import re
import shutil

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")

_BANK_PATTERNS = [
    ("STATE BANK OF INDIA", r"\b(?:state\s+bank\s+of\s+india|s\.?b\.?i\.?|sbin0\d{6})\b"),
    ("HDFC BANK", r"\b(?:hdfc\s+bank|hdfc0\d{6})\b"),
    ("ICICI BANK", r"\b(?:icici\s+bank|icic0\d{6})\b"),
    ("AXIS BANK", r"\b(?:axis\s+bank|utib0\d{6})\b"),
    ("BANK OF BARODA", r"\b(?:bank\s+of\s+baroda|bob|barb0\d{6})\b"),
    ("KOTAK MAHINDRA BANK", r"\b(?:kotak\s+mahindra\s+bank|kkbk0\d{6})\b"),
    ("PUNJAB NATIONAL BANK", r"\b(?:punjab\s+national\s+bank|pnb|punb0\d{6})\b"),
    ("YES BANK", r"\b(?:yes\s+bank|yesb0\d{6})\b"),
    ("INDUSIND BANK", r"\b(?:indusind\s+bank|indb0\d{6})\b"),
    ("CANARA BANK", r"\b(?:canara\s+bank|cnrb0\d{6})\b"),
    ("UNION BANK OF INDIA", r"\b(?:union\s+bank|ubin0\d{6})\b"),
    ("IDBI BANK", r"\b(?:idbi\s+bank|ibkl0\d{6})\b"),
    ("CENTRAL BANK OF INDIA", r"\bc[aeo]ntr[ao]l\s+bank\s+of\s+india\b|\bcbin0\d{6}\b"),
    ("BANK OF INDIA", r"\bbank\s+of\s+india\b|\bbkid0\d{6}\b"),
    ("INDIAN BANK", r"\bindian\s+bank\b|\bidib0\d{6}\b"),
    ("FEDERAL BANK", r"\bfederal\s+bank\b|\bfdrl0\d{6}\b"),
    ("KALUPUR COMMERCIAL CO-OP BANK", r"\bkalupur\b"),
    ("MEHSANA URBAN CO OP BANK", r"\bmehsana\s+urban\b"),
    ("AHMEDABAD DISTRICT CO-OP BANK", r"\badc\s+bank|ahmedabad\s+district\b"),
]

_CHEQUE_MARKERS = [
    r"valid\s+for\s+(?:three|threa|3)\s+months",
    r"\bor\s+bearer\b",
    r"\bor\s+order\b",
    r"\ba/?c\s+payee\b",
    r"\bcts[\s\-]*2010\b",
    r"\bifs\s*code\b|\bifsc\b",
    r"\ba/?c\s*no\.?\b",
    r"\brupees\b",
    r"\bpay\b",
    r"\bcheque\b",
    r"payable\s+at[\-\s]*par",
    r"authorized\s+signat(?:ory|ure)",
]


def ocr_available():
    """Return (available: bool, reason: str) for local tesseract OCR."""
    if not shutil.which("tesseract"):
        return False, "tesseract binary not installed"
    try:
        import PIL.Image  # noqa: F401
        import pytesseract  # noqa: F401
    except ImportError as e:
        return False, f"Python package missing: {e.name}"
    return True, "ready"


_MAIL_CHEQUE_RE = re.compile(
    r"(?:\b(?:cheq(?:ue|u|e|a)?|chq(?:ue|no)?|chque|cheuqe|cheaque|chaque)\b|"
    r"(?:^|[=\-/\s])chq(?:\d|\b|no)|"
    r"(?:=|\-|by\s+|via\s+|mode\s*[:=]\s*)\bcheck\b|"
    r"\bcheck\s*(?:no\.?|#|date|amt|amount|payment|copy|attach))",
    re.I,
)

_KYC_EXCLUDE_RE = re.compile(
    r"(?:income\s*tax\s*department|permanent\s*account\s*number|govt\.?\s*of\s*india|"
    r"unique\s*identification|aadhaar|aadhar|driving\s*licen[cs]e|certificate\s*of\s*registration|"
    r"\b[A-Z]{5}\d{4}[A-Z]\b)",
    re.I,
)

_KYC_FILENAME_HINTS = ("pan", "aadhar", "aadhaar", "kyc", "rc_", "_rc", "dl_", "_dl", "licen", "selfie", "photo")


def has_cheque_filename_or_mail_signal(filenames, mail_subject="", mail_body=""):
    """Layer 1: Fast zero-OCR check for explicit cheque hints in filenames or mail."""
    for fn in filenames or []:
        low = os.path.basename(str(fn)).lower()
        if any(tok in low for tok in ("cheque", "chq", "check_")) and low.endswith(IMAGE_EXTS + (".pdf",)):
            return os.path.basename(str(fn))
    combined = f"{mail_subject or ''} {mail_body or ''}"
    if _MAIL_CHEQUE_RE.search(combined):
        return "__mail_signal__"
    return ""


def parse_cheque_ocr_text(text):
    """
    Determine whether OCR text looks like an Indian bank cheque and extract
    bank_name, chq_no, chq_date, and chq_amount where readable.
    """
    raw = str(text or "")
    low = raw.lower()
    if not low.strip():
        return {"is_cheque": False}

    marker_hits = sum(1 for pat in _CHEQUE_MARKERS if re.search(pat, low))
    if _KYC_EXCLUDE_RE.search(raw) and marker_hits < 2:
        return {"is_cheque": False}
    has_6digit = bool(re.search(r"\b\d{6}\b", raw))
    # Require >= 2 cheque markers OR (1 marker + 6-digit number + 'bank')
    is_cheque = marker_hits >= 2 or (marker_hits >= 1 and has_6digit and "bank" in low)
    if not is_cheque:
        return {"is_cheque": False}

    bank_name = ""
    for canon, pat in _BANK_PATTERNS:
        if re.search(pat, low):
            bank_name = canon
            break

    chq_date = ""
    m_dt = re.search(r"\b(\d{2})[/\-\.\s](\d{2})[/\-\.\s](20\d{2})\b", raw)
    if m_dt:
        chq_date = f"{m_dt.group(1)}/{m_dt.group(2)}/{m_dt.group(3)}"
    else:
        m_compact = re.search(r"\b(\d{2})(\d{2})(20\d{2})\b", raw)
        if m_compact:
            chq_date = f"{m_compact.group(1)}/{m_compact.group(2)}/{m_compact.group(3)}"

    chq_no = ""
    m_micr = re.search(r"[⑈\"']?\s*(\d{6})\s*[⑈\"']?\s*\d{9}", raw)
    if m_micr:
        chq_no = m_micr.group(1)
    else:
        # Only accept explicitly labelled cheque numbers — never random 6-digit numbers from background/address
        m_chq = re.search(r"(?:chq|cheque)\s*(?:no\.?|#|:)?\s*(\d{6})\b", low)
        if m_chq:
            chq_no = m_chq.group(1)

    chq_amount = ""
    m_amt = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]{3,9})(?:/-|\b)", low)
    if m_amt:
        chq_amount = m_amt.group(1).replace(",", "")

    return {
        "is_cheque": True,
        "bank_name": bank_name,
        "chq_no": chq_no,
        "chq_date": chq_date,
        "chq_amount": chq_amount,
    }


def scan_case_images_for_cheque(case_dir, filenames, mail_subject="", mail_body="", use_ocr=False):
    """
    Scan case image attachments for a cheque photo.
    Returns dict: {"is_cheque": bool, "image_filename": str, "bank_name": str, "chq_no": str, "chq_date": str, "chq_amount": str}
    """
    img_files = [fn for fn in (filenames or []) if str(fn).lower().endswith(IMAGE_EXTS)]
    sig = has_cheque_filename_or_mail_signal(filenames, mail_subject=mail_subject, mail_body=mail_body)
    if sig and sig != "__mail_signal__":
        return {
            "is_cheque": True,
            "image_filename": sig if sig.lower().endswith(IMAGE_EXTS) else (img_files[0] if img_files else ""),
            "bank_name": "",
            "chq_no": "",
            "chq_date": "",
            "chq_amount": "",
            "source": "filename",
        }

    if not use_ocr or not case_dir or not img_files:
        if sig == "__mail_signal__":
            return {
                "is_cheque": True,
                "image_filename": "",
                "bank_name": "",
                "chq_no": "",
                "chq_date": "",
                "chq_amount": "",
                "source": "mail",
            }
        return {"is_cheque": False}

    ok, _ = ocr_available()
    if not ok:
        if sig == "__mail_signal__":
            return {
                "is_cheque": True,
                "image_filename": "",
                "bank_name": "",
                "chq_no": "",
                "chq_date": "",
                "chq_amount": "",
                "source": "mail",
            }
        return {"is_cheque": False}

    from PIL import Image, ImageOps, ImageFilter
    import pytesseract

    # Prioritize non-KYC filenames first so PAN/Aadhaar/RC photos aren't scanned before the cheque photo
    ordered_imgs = sorted(
        img_files,
        key=lambda fn: 1 if any(k in os.path.basename(fn).lower() for k in _KYC_FILENAME_HINTS) else 0,
    )

    for fn in ordered_imgs:
        fpath = os.path.join(case_dir, fn)
        if not os.path.isfile(fpath):
            continue
        try:
            with Image.open(fpath) as raw_img:
                img = ImageOps.exif_transpose(raw_img)
                # Try all 4 orientations (0, 90, 180, 270); prioritize sideways first for portrait photos
                rotations = (90, 270, 0, 180) if img.height > img.width else (0, 180, 90, 270)
                for deg in rotations:
                    im_try = img.rotate(deg, expand=True) if deg else img.copy()
                    im_prep = ImageOps.autocontrast(im_try.convert("L"), cutoff=1)
                    max_dim = max(im_prep.width, im_prep.height)
                    if max_dim < 1600:
                        scale = min(2.0, 1800.0 / max(1, max_dim))
                        im_prep = im_prep.resize(
                            (int(im_prep.width * scale), int(im_prep.height * scale)),
                            Image.Resampling.LANCZOS,
                        )
                    elif max_dim > 2200:
                        im_prep.thumbnail((2200, 2200))
                    im_prep = im_prep.filter(ImageFilter.SHARPEN)
                    txt = pytesseract.image_to_string(im_prep, timeout=10)
                    parsed = parse_cheque_ocr_text(txt)
                    if parsed.get("is_cheque"):
                        return {**parsed, "image_filename": fn, "source": "ocr"}
        except Exception:
            continue
    if sig == "__mail_signal__":
        return {
            "is_cheque": True,
            "image_filename": "",
            "bank_name": "",
            "chq_no": "",
            "chq_date": "",
            "chq_amount": "",
            "source": "mail",
        }
    return {"is_cheque": False}
