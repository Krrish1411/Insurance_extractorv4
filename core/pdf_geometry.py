#!/usr/bin/env python3
"""
pdf_geometry.py - Column-aware and bounding-box PDF extraction using
`pdftotext -bbox-layout`. Prevents multi-column text bleed and diagonal
watermark interference across Go Digit, Zuno, Bajaj, Universal Sompo, and Tata AIG.
"""

import re
import subprocess
import xml.etree.ElementTree as ET


def extract_bbox_pages(pdf_path):
    """
    Run `pdftotext -bbox-layout` and return list of pages:
    [{"width": float, "height": float, "words": [{"t", "x0", "y0", "x1", "y1", "yc", "h"}]}]
    Returns [] if pdftotext fails or yields empty pages.
    """
    try:
        res = subprocess.run(
            ["pdftotext", "-bbox-layout", pdf_path, "-"],
            capture_output=True, text=True, timeout=30
        )
        xml_out = res.stdout or ""
    except Exception:
        return []

    if "<page" not in xml_out:
        return []

    # Strip invalid XML 1.0 control characters emitted by some PDFs (e.g. Bajaj)
    xml_out = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', xml_out)
    xml_out = re.sub(r'\sxmlns="[^"]+"', "", xml_out)
    try:
        root = ET.fromstring(xml_out)
    except Exception:
        # Fallback: escape stray ampersands
        try:
            xml_safe = re.sub(r'&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)', '&amp;', xml_out)
            root = ET.fromstring(xml_safe)
        except Exception:
            return []

    pages = []
    for p_el in root.findall(".//page"):
        w = float(p_el.attrib.get("width", 595.0))
        h = float(p_el.attrib.get("height", 842.0))
        words = []
        for wd in p_el.findall(".//word"):
            txt = (wd.text or "").strip()
            if not txt:
                continue
            x0 = float(wd.attrib["xMin"])
            y0 = float(wd.attrib["yMin"])
            x1 = float(wd.attrib["xMax"])
            y1 = float(wd.attrib["yMax"])
            words.append({
                "t": txt,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "yc": (y0 + y1) / 2.0,
                "h": y1 - y0,
                "w": x1 - x0,
            })
        pages.append({"width": w, "height": h, "words": words})
    return pages


def _group_words_into_lines(words, y_tol=3.2):
    if not words:
        return []
    sorted_w = sorted(words, key=lambda wd: (round(wd["yc"], 1), wd["x0"]))
    lines = []
    cur = [sorted_w[0]]
    cur_y = sorted_w[0]["yc"]
    for wd in sorted_w[1:]:
        if abs(wd["yc"] - cur_y) <= y_tol:
            cur.append(wd)
            cur_y = sum(x["yc"] for x in cur) / len(cur)
        else:
            cur.sort(key=lambda x: x["x0"])
            lines.append(cur)
            cur = [wd]
            cur_y = wd["yc"]
    if cur:
        cur.sort(key=lambda x: x["x0"])
        lines.append(cur)
    return lines


def _join_line(line_words):
    if not line_words:
        return ""
    parts = [line_words[0]["t"]]
    for prev, curr in zip(line_words, line_words[1:]):
        gap = curr["x0"] - prev["x1"]
        if gap > 18:
            parts.append("   ")
        else:
            parts.append(" ")
        parts.append(curr["t"])
    return "".join(parts).strip()


def filter_watermark_words(words):
    """Filter vertical/rotated watermark characters that distort horizontal tables."""
    clean = []
    for wd in words:
        # Normal body text height is ~5-16pt; vertical/rotated watermark shards often have tall boxes or zero width
        if wd["h"] > 22 and len(wd["t"]) <= 5:
            continue
        clean.append(wd)
    return clean


def split_columns_text(pages, split_ratio=0.5):
    """
    Reconstruct text with Left Column completely separated from Right Column per page.
    Eliminates cross-column bleed in two-column schedules (Bajaj, Universal Sompo, etc.).
    """
    chunks = []
    for pg in pages:
        words = filter_watermark_words(pg["words"])
        mid = pg["width"] * split_ratio
        left = [wd for wd in words if (wd["x0"] + wd["x1"]) / 2.0 < mid]
        right = [wd for wd in words if (wd["x0"] + wd["x1"]) / 2.0 >= mid]
        left_lines = [_join_line(ln) for ln in _group_words_into_lines(left)]
        right_lines = [_join_line(ln) for ln in _group_words_into_lines(right)]
        chunks.append("\n".join(left_lines + ["---COL_SPLIT---"] + right_lines))
    return "\n===PAGE===\n".join(chunks)


def clean_horizontal_text(pages):
    """Reconstruct clean full-width lines per page after dropping rotated watermark shards."""
    out_pages = []
    for pg in pages:
        words = filter_watermark_words(pg["words"])
        lines = [_join_line(ln) for ln in _group_words_into_lines(words)]
        out_pages.append("\n".join(lines))
    return "\n===PAGE===\n".join(out_pages)


def find_same_row_right(pages, label_pattern, y_tol=4.5, max_x=None, min_x=None):
    """
    Find the first line matching `label_pattern` and return text strictly to the
    right of the matched label on the same horizontal row.
    """
    rx = re.compile(label_pattern, re.IGNORECASE)
    for pg in pages:
        words = filter_watermark_words(pg["words"])
        for ln in _group_words_into_lines(words, y_tol=y_tol):
            joined = " ".join(w["t"] for w in ln)
            m = rx.search(joined)
            if not m:
                continue
            # Map character index end to word index
            char_pos = 0
            label_end_x = ln[0]["x0"]
            for wd in ln:
                end_pos = char_pos + len(wd["t"])
                if end_pos >= m.end():
                    label_end_x = wd["x1"]
                    break
                char_pos = end_pos + 1
            right_words = [
                wd for wd in ln
                if wd["x0"] > label_end_x + 2
                and (max_x is None or wd["x1"] <= max_x)
                and (min_x is None or wd["x0"] >= min_x)
            ]
            if right_words:
                return " ".join(w["t"] for w in right_words).strip()
    return ""


def find_same_row_value_in_column(pages, label_pattern, col_x_min=0, col_x_max=9999, y_tol=4.5):
    """
    Search within a horizontal x-band (e.g., left column x<300 or right column x>=300)
    and return the text/number to the right of `label_pattern` on that exact y-row.
    """
    rx = re.compile(label_pattern, re.IGNORECASE)
    for pg in pages:
        band_words = [
            wd for wd in filter_watermark_words(pg["words"])
            if col_x_min <= (wd["x0"] + wd["x1"]) / 2.0 <= col_x_max
        ]
        for ln in _group_words_into_lines(band_words, y_tol=y_tol):
            joined = " ".join(w["t"] for w in ln)
            m = rx.search(joined)
            if not m:
                continue
            char_pos = 0
            label_end_x = ln[0]["x0"]
            for wd in ln:
                end_pos = char_pos + len(wd["t"])
                if end_pos >= m.end():
                    label_end_x = wd["x1"]
                    break
                char_pos = end_pos + 1
            right_words = [wd for wd in ln if wd["x0"] > label_end_x + 2]
            if right_words:
                return " ".join(w["t"] for w in right_words).strip()
    return ""


def extract_table_cells(pages, anchor_keywords, row_max_dy=95):
    """
    Locate a table header band containing `anchor_keywords` (all must match in a 35pt y-band),
    infer column boundaries from header words, and extract the data row(s) below.
    Returns dict mapping lowercase header snippet -> joined cell text.
    """
    for pg in pages:
        words = filter_watermark_words(pg["words"])
        lines = _group_words_into_lines(words, y_tol=4.0)
        for idx in range(len(lines)):
            line0_txt = " ".join(w["t"] for w in lines[idx]).lower()
            if not any(kw.lower() in line0_txt for kw in anchor_keywords):
                continue
            # Merge 1-4 adjacent header lines within 36pt y-span (avoids pulling section titles like "Vehicle details")
            y_start = lines[idx][0]["y0"]
            hdr_words = []
            last_hdr_idx = idx
            for j in range(idx, min(idx + 5, len(lines))):
                if lines[j][0]["y1"] - y_start <= 36:
                    hdr_words.extend(lines[j])
                    last_hdr_idx = j
                else:
                    break
            hdr_text = " ".join(w["t"] for w in hdr_words).lower()
            if not all(kw.lower() in hdr_text for kw in anchor_keywords):
                continue

            # Cluster header words horizontally into column centers
            hdr_words.sort(key=lambda w: w["x0"])
            cols = []
            for wd in hdr_words:
                placed = False
                for col in cols:
                    if not (wd["x1"] < col["x0"] - 4 or wd["x0"] > col["x1"] + 4):
                        col["words"].append(wd)
                        col["x0"] = min(col["x0"], wd["x0"])
                        col["x1"] = max(col["x1"], wd["x1"])
                        placed = True
                        break
                if not placed:
                    cols.append({"x0": wd["x0"], "x1": wd["x1"], "words": [wd]})
            cols.sort(key=lambda c: c["x0"])
            if len(cols) < 3:
                continue

            # Compute column midpoints
            bounds = []
            for ci, col in enumerate(cols):
                left_b = 0.0 if ci == 0 else (cols[ci - 1]["x1"] + col["x0"]) / 2.0
                right_b = pg["width"] if ci == len(cols) - 1 else (col["x1"] + cols[ci + 1]["x0"]) / 2.0
                label = " ".join(
                    w["t"] for w in sorted(col["words"], key=lambda x: (x["y0"], x["x0"]))
                )
                bounds.append({"label": label, "l": left_b, "r": right_b, "vals": []})

            hdr_bottom = max(w["y1"] for w in hdr_words)
            # Collect data words directly below header up to row_max_dy or blank section gap
            data_words = [
                w for w in words
                if hdr_bottom + 1 < w["yc"] <= hdr_bottom + row_max_dy
            ]
            # Stop before next sub-header or section divider if there is a big vertical gap (>22pt)
            data_lines = _group_words_into_lines(data_words, y_tol=4.0)
            kept_lines = []
            prev_y = hdr_bottom
            for dln in data_lines:
                line_txt = " ".join(w["t"] for w in dln).lower()
                if any(stop in line_txt for stop in ("engine number", "vehicle engine", "insured's declared", "trailer idv", "c. coverage", "endorsement")):
                    break
                if kept_lines and (dln[0]["y0"] - prev_y) > 20:
                    break
                kept_lines.append(dln)
                prev_y = max(w["y1"] for w in dln)

            for dln in kept_lines:
                for wd in dln:
                    xc = (wd["x0"] + wd["x1"]) / 2.0
                    for b in bounds:
                        if b["l"] <= xc < b["r"]:
                            b["vals"].append(wd)
                            break

            result = {}
            for b in bounds:
                val_lines = _group_words_into_lines(b["vals"], y_tol=4.0)
                joined = " ".join(" ".join(w["t"] for w in vln) for vln in val_lines).strip()
                result[b["label"]] = joined
            return result
    return {}
