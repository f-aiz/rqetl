#!/usr/bin/env python3
"""
apply_mapping.py

Improved apply_mapping that attempts to detect the real header row in Excel sheets
by scanning the top N rows and matching against mapping.source_col names.
Supports dry-run and commit modes and writes a JSON report per sheet.

This version handles JSON serialization of datetime and numpy/pandas types.
"""
import argparse
import json
import os
import re
from pathlib import Path
from typing import List, Dict, Any
import pandas as pd
import datetime
import logging

# optional numpy detection
try:
    import numpy as np
except Exception:
    np = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# ----------------- helpers for transforms -----------------

def parse_transform_pipeline(pipe: str):
    """Parse transform string like 'strip|cast:date|format:%Y-%m-%d' into list of tokens"""
    parts = pipe.split("|") if pipe else []
    toks = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if ":" in p:
            k, arg = p.split(":", 1)
            toks.append((k, arg))
        else:
            toks.append((p, None))
    return toks

def apply_transforms(value, transforms):
    """Apply list of (op,arg) transforms. Returns (new_value, error_message or None)"""
    v = value
    try:
        for op, arg in transforms:
            if v is None or (isinstance(v, float) and pd.isna(v)):
                # preserve None unless transform explicitly fills
                if op == "fillna" and arg is not None:
                    v = arg
                else:
                    # keep None
                    return (None, None)
            if op in ("strip", "trim"):
                v = str(v).strip()
            elif op == "lower":
                v = str(v).lower()
            elif op == "upper":
                v = str(v).upper()
            elif op == "replace":
                # expect arg like "regex->repl" or "old->new"
                if arg is None:
                    continue
                if "->" in arg:
                    pat, repl = arg.split("->", 1)
                    v = re.sub(pat, repl, str(v))
                else:
                    v = str(v).replace(arg, "")
            elif op == "cast":
                if arg == "date":
                    # pandas to_datetime
                    v = pd.to_datetime(v, errors="raise")
                    # Normalise to ISO
                    if isinstance(v, (pd.Timestamp,)):
                        v = v.to_pydatetime().isoformat()
                    elif isinstance(v, datetime.date):
                        v = datetime.datetime.combine(v, datetime.time()).isoformat()
                elif arg in ("float", "numeric"):
                    v = float(str(v).replace(",", "").replace("₹", "").replace("Rs.", "").strip())
                elif arg in ("int", "integer"):
                    v = int(float(str(v).replace(",", "").strip()))
                else:
                    # unknown cast: pass-through
                    pass
            elif op == "scale":
                mul = float(arg) if arg is not None else 1.0
                v = float(v) * mul
            elif op == "map":
                # arg is JSON string of mapping or a path to mapping file
                try:
                    m = json.loads(arg)
                except:
                    # if it's a file path, attempt to open
                    p = Path(arg)
                    if p.exists():
                        m = json.loads(p.read_text(encoding="utf-8"))
                    else:
                        m = {}
                v = m.get(str(v), v)
            elif op == "fillna":
                v = arg
            else:
                # unknown op: ignore
                pass
        return (v, None)
    except Exception as e:
        return (None, str(e))

# ----------------- JSON serializer helper -----------------

def _json_default(o):
    """JSON serializer for objects not serializable by default json code"""
    # pandas / numpy types
    try:
        import pandas as _pd
        if isinstance(o, (_pd.Timestamp, _pd.DatetimeTZDtype if hasattr(_pd, "DatetimeTZDtype") else object)):
            try:
                return o.to_pydatetime().isoformat()
            except Exception:
                return str(o)
    except Exception:
        pass

    if isinstance(o, (datetime.datetime, datetime.date)):
        return o.isoformat()
    if np is not None:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.ndarray,)):
            return o.tolist()
    # fallback to string
    try:
        return str(o)
    except Exception:
        return None

# ----------------- core apply logic -----------------

def load_mappings(mapping_path: Path) -> List[Dict[str,Any]]:
    data = json.loads(mapping_path.read_text(encoding="utf-8"))
    return data.get("mappings", [])

def detect_header_row_by_mapping(raw_df: pd.DataFrame, candidate_src_cols: List[str], max_scan_rows:int=15):
    """
    Scan first max_scan_rows of raw_df (header=None) and choose the best row index that matches candidate_src_cols.
    Returns header_row_index (0-based) or None.
    """
    def normalize_cell(x):
        if x is None:
            return ""
        if isinstance(x, float) and pd.isna(x):
            return ""
        return str(x).strip().lower()

    def row_score(row_vals, candidates):
        rv = [normalize_cell(x) for x in row_vals]
        score = 0
        for c in candidates:
            lc = str(c).strip().lower()
            if not lc:
                continue
            # exact match
            if lc in rv:
                score += 2
            else:
                # substring matches
                for v in rv:
                    if lc and lc in v:
                        score += 1
                        break
        return score

    max_rows = min(max_scan_rows, len(raw_df))
    best_idx = None
    best_score = -1
    for i in range(max_rows):
        s = row_score(raw_df.iloc[i].tolist(), candidate_src_cols)
        if s > best_score and s > 0:
            best_score = s
            best_idx = i
    return best_idx

def apply_mapping_to_sheet(df: pd.DataFrame, mappings: List[Dict[str,Any]], source_file_basename: str):
    """
    - mappings: list for this sheet
    Returns a tuple (clean_df, report) where report has failed rows and a sample diff
    """
    # Build rename map and transform map
    rename_map = {}
    transform_map = {}
    for m in mappings:
        src = m["source_col"]
        tgt = m["target_col"]
        rename_map[src] = tgt
        transform_map[tgt] = parse_transform_pipeline(m.get("transformation",""))

    # copy columns that exist in df (only mapped cols)
    present_src_cols = [c for c in rename_map.keys() if c in df.columns]
    if not present_src_cols:
        return (pd.DataFrame(), {"error": "no source columns found for this sheet", "mapped_columns": list(rename_map.keys())})

    # create cleaned df with target column names
    cleaned = pd.DataFrame()
    cleaned["source_file"] = source_file_basename
    cleaned["source_sheet"] = df.attrs.get("_sheet_name", None) or ""
    for src in present_src_cols:
        tgt = rename_map[src]
        # copy column values (preserve dtype until transforms apply)
        cleaned[tgt] = df[src]

    # apply transforms row-wise and capture errors
    failed_rows = []
    diffs = []
    for idx, row in cleaned.iterrows():
        row_before = row.to_dict()
        row_after = {}
        row_failed = False
        fail_reasons = {}
        for col in cleaned.columns:
            val = row[col]
            transforms = transform_map.get(col, [])
            new_val, err = apply_transforms(val, transforms)
            if err:
                row_failed = True
                fail_reasons[col] = err
            row_after[col] = new_val
        if row_failed:
            failed_rows.append({"index": int(idx), "before": row_before, "after": row_after, "errors": fail_reasons})
        # record a sample diff for first N rows
        if len(diffs) < 10:
            diffs.append({"index": int(idx), "before": row_before, "after": row_after})
        # update cleaned row
        for k, v in row_after.items():
            cleaned.at[idx, k] = v

    report = {"n_rows": int(cleaned.shape[0]), "n_failed": len(failed_rows), "failed_rows_sample": failed_rows[:10], "diff_sample": diffs}
    return (cleaned, report)

def run_for_file(source_path: Path, mapping_path: Path, out_dir: Path, dry_run=True, commit=False):
    source_base = source_path.name
    mappings = load_mappings(mapping_path)
    if not mappings:
        raise RuntimeError("No mappings found in mapping file")

    # group mappings by sheet
    by_sheet = {}
    for m in mappings:
        sheet = m.get("sheet", "sheet0")
        by_sheet.setdefault(sheet, []).append(m)

    results = {}
    for sheet, sheet_mappings in by_sheet.items():
        logging.info("Processing %s -> sheet %s (mappings: %d)", source_base, sheet, len(sheet_mappings))
        try:
            # Read without header so we can detect where the real header row is
            raw = pd.read_excel(source_path, sheet_name=sheet, engine="openpyxl", header=None)
            raw = raw.reset_index(drop=True)
            # candidate header names from mapping (source_col)
            candidate_src = [m['source_col'] for m in sheet_mappings if 'source_col' in m and m['source_col'] is not None]

            # detect header row index (0-based)
            header_idx = detect_header_row_by_mapping(raw, candidate_src, max_scan_rows=15)
            if header_idx is not None:
                header_vals = raw.iloc[header_idx].tolist()
                cols = [ (str(x).strip() if (x is not None and not (isinstance(x,float) and pd.isna(x))) else "") for x in header_vals ]
                df = raw.iloc[header_idx+1:].copy()
                df.columns = cols
            else:
                # fallback: read normally using pandas default (first row as header)
                df = pd.read_excel(source_path, sheet_name=sheet, engine="openpyxl")
            # attach sheet name
            df.attrs["_sheet_name"] = sheet
        except Exception as e:
            logging.exception("Failed to read sheet %s: %s", sheet, e)
            results[sheet] = {"error": str(e)}
            continue

        cleaned, report = apply_mapping_to_sheet(df, sheet_mappings, source_base)
        # write cleaned output (if commit)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_csv = out_dir / f"{source_path.stem}_{sheet}_cleaned.csv"
        report_path = out_dir / f"{source_path.stem}_{sheet}_report.json"
        # write cleaned CSV regardless (helpful for inspection); if commit==False we mark as not finalized
        try:
            cleaned.to_csv(out_csv, index=False)
        except Exception as e:
            logging.exception("Failed to write cleaned csv: %s", e)
        # write report (use custom default for datetimes/numpy/pandas)
        report_payload = {"source": str(source_path), "sheet": sheet, "report": report, "mapping_summary": {"mappings_count": len(sheet_mappings)}}
        try:
            report_text = json.dumps(report_payload, indent=2, default=_json_default)
            report_path.write_text(report_text, encoding="utf-8")
        except Exception as e:
            logging.exception("Failed to write report json: %s", e)
            # fallback: write a minimal report
            report_path.write_text(json.dumps({"source": str(source_path), "sheet": sheet, "error_writing_report": str(e)}), encoding="utf-8")
        results[sheet] = {"clean_csv": str(out_csv), "report": str(report_path), "report_obj": report}

        # if commit is requested, we leave the cleaned CSV as the canonical output and mark commit time
        if commit:
            done_marker = out_dir / f".committed_{source_path.stem}_{sheet}"
            done_marker.write_text(f"committed: {datetime.datetime.utcnow().isoformat()}Z", encoding="utf-8")

    return results

# ----------------- CLI -----------------

def cli():
    parser = argparse.ArgumentParser(description="Apply LLM-provided mapping rules to Excel files (dry-run or commit).")
    parser.add_argument("--source", required=True, help="Path to source Excel file")
    parser.add_argument("--mapping", required=True, help="Path to mapping JSON (LLM output following mapping_contract.json)")
    parser.add_argument("--out_dir", default="work/cleaned", help="Output directory")
    parser.add_argument("--dry-run", action="store_true", help="Run in dry-run mode (default if --commit not provided)")
    parser.add_argument("--commit", action="store_true", help="Mark as committed (writes commit marker).")
    args = parser.parse_args()

    source_path = Path(args.source)
    mapping_path = Path(args.mapping)
    out_dir = Path(args.out_dir)
    dry_run = args.dry_run or (not args.commit)
    commit = args.commit

    if not source_path.exists():
        print("Source file not found:", source_path)
        return
    if not mapping_path.exists():
        print("Mapping file not found:", mapping_path)
        return

    res = run_for_file(source_path, mapping_path, out_dir, dry_run=dry_run, commit=commit)
    print(json.dumps(res, indent=2, default=_json_default))

if __name__ == "__main__":
    cli()
