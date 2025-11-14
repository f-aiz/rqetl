# backend/utils.py
import pandas as pd
import re
import math
import json
import uuid
from pathlib import Path
from openpyxl import load_workbook

# ---------------- safe read ----------------

def _safe_read_excel(path, max_rows_preview=10000, sheet_name=0):
    """
    Read excel safely (pandas) with openpyxl engine.
    Returns (df, error_message)
    """
    try:
        # Use engine explicitly
        if sheet_name is None:
            df = pd.read_excel(path, engine="openpyxl")
        else:
            df = pd.read_excel(path, sheet_name=sheet_name, engine="openpyxl")
        if df.shape[0] > max_rows_preview:
            df = df.head(max_rows_preview)
        return df, None
    except Exception as e:
        return None, str(e)


# ---------------- validation ----------------

def validate_excel(path):
    """
    Basic checks on the workbook: readable, row_count (first sheet), merged cells, sheet list.
    Returns small dict with warnings/errors.
    """
    out = {"file": path, "readable": False, "row_count": 0, "warnings": [], "errors": []}
    df, err = _safe_read_excel(path, max_rows_preview=2000, sheet_name=0)
    if err:
        out["errors"].append(f"read_error: {err}")
        return out

    out["readable"] = True
    out["row_count"] = int(df.shape[0])
    if df.shape[0] == 0:
        out["warnings"].append("file has zero rows")

    # merged cell detection (best-effort)
    try:
        wb = load_workbook(path, read_only=True)
        merged = []
        for ws in wb.worksheets:
            if getattr(ws, "merged_cells", None) and ws.merged_cells.ranges:
                merged.extend([str(r) for r in ws.merged_cells.ranges])
        if merged:
            out["warnings"].append(f"merged_cells found: {len(merged)} ranges (may affect parsing)")
        out["sheets"] = wb.sheetnames
    except Exception:
        # silently ignore workbook-level failures but leave readable True
        pass

    return out


# ---------------- header detection helpers ----------------

def _normalize_header_cells(cells):
    """
    Normalize candidate header cells:
    - strip whitespace/newlines
    - convert common null-like tokens to empty string
    """
    norm = []
    for c in cells:
        if c is None:
            norm.append("")
            continue
        s = str(c).strip().replace("\n", " ").replace("\r", " ")
        s = " ".join(s.split())
        # treat common null-like tokens as empty header
        if s.lower() in ("nan", "none", "null", ""):
            norm.append("")
        else:
            norm.append(s)
    return norm

def _is_likely_header_row(row_values, min_nonempty_ratio=0.4):
    non_empty = sum(1 for v in row_values if str(v).strip() != "" and str(v).strip().lower() != "nan")
    total = len(row_values) if row_values else 1
    return (non_empty / total) >= min_nonempty_ratio

def _dedupe_headers(headers):
    """
    Turn headers list into safe, unique header names.
    Empty headers become col_{i+1}. Duplicates get _N suffixes.
    """
    out = []
    counts = {}
    for i, h in enumerate(headers):
        # treat empty or whitespace-only header as default name col_{i+1}
        base = h if (isinstance(h, str) and h.strip() != "") else f"col_{i+1}"
        # dedupe
        if base in counts:
            counts[base] += 1
            new = f"{base}_{counts[base]}"
        else:
            counts[base] = 0
            new = base
        out.append(new)
    return out


# ---------------- core compact profile generator ----------------

def _detect_header_and_extract_from_df(df, original_path, sheet_name=None,
                                       max_header_search=10, sample_n=5, raw_preview_rows=10):
    """
    Operates on a pandas DataFrame and returns a compact profile dict.
    Samples and raw_preview sizes are limited to stay LLM-safe.
    """
    work_df = df.copy().reset_index(drop=True)
    nrows = work_df.shape[0]
    search_rows = min(max_header_search, nrows) if nrows > 0 else 0
    keyword_boost_keys = ["date","time","txn","trans","invoice","id","product","item","qty","quantity","price","amount","total","email","name","cust","store","location"]

    candidates = []
    for r in range(search_rows):
        raw_cells = work_df.iloc[r].tolist()
        cells_norm = _normalize_header_cells(raw_cells)
        base_score = 0.5 if _is_likely_header_row(cells_norm) else 0.1

        non_empty = [c for c in cells_norm if c != ""]
        uniq_count = len(set([c.lower() for c in non_empty]))
        uniq_score = (uniq_count / (len(cells_norm) if len(cells_norm) > 0 else 1)) * 0.3

        kw_score = 0.0
        for c in cells_norm:
            lc = c.lower()
            for kw in keyword_boost_keys:
                if kw in lc:
                    kw_score += 0.08

        # small type contrast across next few rows
        follow_rows = []
        for rr in range(r+1, min(r+6, nrows)):
            follow_rows.append(work_df.iloc[rr].tolist())
        col_contrast = 0
        total_cols = max(1, len(cells_norm))
        for ci, header_cell in enumerate(cells_norm):
            header_str = str(header_cell).strip()
            below_vals = []
            for fr in follow_rows:
                if ci < len(fr):
                    below_vals.append(fr[ci])
            num_numeric = 0
            num_date_like = 0
            for v in below_vals:
                if v is None or (isinstance(v, float) and math.isnan(v)):
                    continue
                s = str(v).strip()
                if s == "":
                    continue
                try:
                    _ = float(str(s).replace(",", "").replace("₹", "").replace("Rs.", "").strip())
                    num_numeric += 1
                    continue
                except:
                    pass
                try:
                    _ = pd.to_datetime(s, errors="raise")
                    num_date_like += 1
                except:
                    pass
            header_is_text = not header_str.replace(".", "", 1).isdigit() and header_str != ""
            if header_is_text and (num_numeric + num_date_like) >= max(1, len(below_vals)//2 if len(below_vals)>0 else 1):
                col_contrast += 1
        contrast_score = (col_contrast / total_cols) * 0.2

        score = base_score + uniq_score + kw_score + contrast_score
        candidates.append({"row": r, "cells": cells_norm, "score": score})

    if not candidates:
        chosen_row = 0
        chosen_cells = _normalize_header_cells(work_df.iloc[0].tolist()) if nrows > 0 else []
        chosen_score = 0.0
    else:
        candidates = sorted(candidates, key=lambda x: x["score"], reverse=True)
        best = candidates[0]
        chosen_row = best["row"]
        chosen_cells = best["cells"]
        chosen_score = float(best["score"])

    notes = []
    if chosen_score < 0.3:
        notes.append(f"Header detection low confidence (score={chosen_score:.2f}). Falling back to first row as header.")
        chosen_row = 0
        chosen_cells = _normalize_header_cells(work_df.iloc[0].tolist()) if nrows > 0 else []

    headers = _dedupe_headers([c if c is not None else "" for c in chosen_cells])

    # build data_df starting after header row, then set headers (pad/truncate)
    data_start = chosen_row + 1
    if data_start >= nrows:
        data_df = work_df.iloc[[]]
    else:
        data_df = work_df.iloc[data_start:].copy()
        # align columns count to headers
        data_df.columns = range(len(data_df.columns))
        desired_cols = list(range(len(headers)))
        data_df = data_df.reindex(columns=desired_cols)
        data_df.columns = headers

    # small masking helper
    email_re = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
    phone_re = re.compile(r"(\+?\d[\d\-\s\(\)]{5,}\d)")

    def _mask_value(v):
        if v is None:
            return None
        s = str(v).strip()
        # email
        if email_re.search(s):
            return "<EMAIL>"

        # try numeric
        try:
            num = float(s.replace(",", "").replace("₹", "").replace("Rs.", "").strip())
            # keep ints as ints
            if num.is_integer():
                return int(num)
            return num
        except:
            pass

        # try date (prefer date detection before phone detection)
        try:
            dt = pd.to_datetime(s, errors="raise")
            # normalize to ISO
            return dt.isoformat()
        except:
            pass

        # phone detection: extract digits and require at least 7 digits
        digits = re.sub(r"\D", "", s)
        if len(digits) >= 7:
            # avoid marking strings that look like dates with separators
            if not re.search(r"[/-]", s):
                return "<PHONE>"

        # long text truncate
        if len(s) > 120:
            return s[:117] + "..."
        return s

    # samples (limited)
    samples = []
    for _, row in data_df.head(sample_n).iterrows():
        rec = {}
        for c in data_df.columns:
            rec[str(c)] = _mask_value(row[c]) if c in row.index else None
        samples.append(rec)

    # column stats (light)
    col_stats = {}
    for c in headers:
        if c in data_df.columns:
            series = data_df[c]
            nulls = int(series.isna().sum())
            uniques = int(series.nunique(dropna=True))
            type_guess = "unknown"
            non_null = series.dropna().astype(str).head(20).tolist()
            if len(non_null) == 0:
                type_guess = "empty"
            else:
                num_count = 0
                date_count = 0
                for v in non_null:
                    vstr = str(v).strip()
                    try:
                        float(vstr.replace(",", "").replace("₹", "").replace("Rs.", "").strip())
                        num_count += 1
                    except:
                        try:
                            _ = pd.to_datetime(vstr, errors="raise")
                            date_count += 1
                        except:
                            pass
                if num_count >= max(1, len(non_null)//2):
                    type_guess = "numeric"
                elif date_count >= max(1, len(non_null)//2):
                    type_guess = "date"
                else:
                    type_guess = "string"
            col_stats[str(c)] = {"nulls": nulls, "unique": uniques, "type_guess": type_guess}
        else:
            col_stats[str(c)] = {"nulls": None, "unique": None, "type_guess": "unknown"}

    # raw preview (small; top rows as strings)
    raw_preview = []
    for i in range(min(raw_preview_rows, nrows)):
        raw_preview.append([None if (v is None or (isinstance(v, float) and math.isnan(v))) else str(v) for v in work_df.iloc[i].tolist()])

    profile = {
        "file": str(original_path),
        "sheet": sheet_name if sheet_name is not None else "sheet0",
        "header_row_1_indexed": chosen_row + 1,
        "header_row_zero_indexed": chosen_row,
        "chosen_score": chosen_score,
        "headers": headers,
        "samples": samples,
        "column_stats": col_stats,
        "raw_preview": raw_preview,
        "notes": notes
    }
    return profile


# ---------------- public API: generate profiles ----------------

def generate_schema_profiles(path, out_dir=None, max_header_search=10, sample_n=5, raw_preview_rows=10):
    """
    For an excel file path, generate a compact profile JSON per sheet.
    Writes files into out_dir (default work/schemas/) and returns list of written file paths.
    """
    if out_dir is None:
        out_dir = Path.cwd() / "work" / "schemas"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    written = []
    # list sheets robustly
    try:
        wb = load_workbook(path, read_only=True)
        sheet_names = wb.sheetnames
    except Exception:
        try:
            xl = pd.ExcelFile(path, engine="openpyxl")
            sheet_names = xl.sheet_names
        except Exception as e:
            err_path = out_dir / f"profile_{Path(path).stem}_error_{uuid.uuid4().hex}.json"
            payload = {"file": str(path), "error": f"cannot list sheets: {e}"}
            with err_path.open("w", encoding="utf-8") as fh:
                json.dump(payload, fh, default=str, indent=2)
            return [str(err_path)]

    for sheet in sheet_names:
        try:
            df_sheet = pd.read_excel(path, sheet_name=sheet, engine="openpyxl")
            profile = _detect_header_and_extract_from_df(
                df_sheet, path, sheet_name=sheet,
                max_header_search=max_header_search,
                sample_n=sample_n,
                raw_preview_rows=raw_preview_rows
            )
            safe_sheet = str(sheet).replace("/", "_").replace("\\", "_").replace(" ", "_")
            fname = f"profile_{Path(path).stem}_{safe_sheet}_{uuid.uuid4().hex}.json"
            out_path = out_dir / fname
            with out_path.open("w", encoding="utf-8") as fh:
                json.dump(profile, fh, default=str, indent=2)
            written.append(str(out_path))
        except Exception as e:
            safe_sheet = str(sheet).replace("/", "_").replace("\\", "_").replace(" ", "_")
            fname = f"profile_{Path(path).stem}_{safe_sheet}_{uuid.uuid4().hex}.json"
            out_path = out_dir / fname
            profile = {"file": str(path), "sheet": sheet, "error": str(e)}
            with out_path.open("w", encoding="utf-8") as fh:
                json.dump(profile, fh, default=str, indent=2)
            written.append(str(out_path))

    return written
