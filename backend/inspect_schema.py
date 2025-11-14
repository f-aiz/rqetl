# inspect_schema.py
"""
Robust schema inspector that converts ALL parts of the profile to JSON-safe values.
"""

import argparse
import json
import os
import pandas as pd
from pathlib import Path
from datetime import datetime, date  # <-- CRITICAL FIX

# ----------------------------------------------------
# JSON SAFE HELPERS
# ----------------------------------------------------

def json_safe(v):
    """Convert any value (including Python datetime) to JSON-safe."""
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.isoformat()
    if pd.isna(v):
        return None
    return v

def json_safe_row(row: dict):
    """Convert each row to JSON-safe, including keys."""
    return {str(k): json_safe(v) for k, v in row.items()}

def json_safe_columns(cols: dict):
    """Ensure column metadata is fully JSON safe."""
    out = {}
    for k, v in cols.items():
        safe_k = str(k)
        if isinstance(v, dict):
            out[safe_k] = {str(kk): json_safe(vv) for kk, vv in v.items()}
        else:
            out[safe_k] = json_safe(v)
    return out

# ----------------------------------------------------
# HEADER DETECTION
# ----------------------------------------------------

def detect_header_row(df: pd.DataFrame):
    """Pick the row that looks most like a header."""
    for i in range(min(10, len(df))):
        row = df.iloc[i]
        str_count = sum(isinstance(x, str) for x in row)
        if str_count >= len(row) * 0.5:
            return i
    return 0

def read_file_head(path: str, sheet: str = None, nrows: int = 20):
    if path.lower().endswith((".xls", ".xlsx", ".xlsb")):
        return pd.read_excel(path, sheet_name=sheet, nrows=nrows)
    return pd.read_csv(path, nrows=nrows)

# ----------------------------------------------------
# MAIN LOGIC
# ----------------------------------------------------

def inspect_schema(path: str, sheet: str = None):
    # 1. small preview
    head = read_file_head(path, sheet)
    header_row = detect_header_row(head)

    # 2. read full file after header detection
    if path.lower().endswith((".xls", ".xlsx", ".xlsb")):
        df = pd.read_excel(path, sheet_name=sheet, header=header_row)
    else:
        df = pd.read_csv(path, header=header_row)

    # Ensure column names are strings
    df.columns = [str(c) for c in df.columns]

    # Column metadata
    columns = {}
    for col in df.columns:
        dtype = str(df[col].dtype)
        nulls = int(df[col].isna().sum())
        columns[col] = {"dtype": dtype, "null_count": nulls}

    # Sample rows — FULL conversion here (previous bug came from here)
    sample_rows = []
    for r in df.head(20).to_dict(orient="records"):
        safe = {str(k): json_safe(v) for k, v in r.items()}
        sample_rows.append(safe)

    profile = {
        "file_name": os.path.basename(path),
        "path": str(Path(path).resolve()),
        "sheet": sheet,
        "header_row_zero_indexed": header_row,
        "row_count": len(df),
        "columns": json_safe_columns(columns),
        "sample_rows": sample_rows
    }

    return profile

# ----------------------------------------------------
# CLI
# ----------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--out_dir", required=True)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    profile = inspect_schema(args.file, args.sheet)

    out_path = Path(args.out_dir) / f"profile_{profile['file_name']}_{args.sheet}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(profile, f, indent=2, ensure_ascii=False)

    print("Profile written:", out_path)


if __name__ == "__main__":
    main()
