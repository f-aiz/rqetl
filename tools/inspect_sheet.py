# tools/inspect_sheet.py
import pandas as pd
import argparse
from pathlib import Path

def inspect(path: Path, sheet: str, nrows: int = 20):
    print("Reading:", path, "sheet:", sheet)
    df = pd.read_excel(path, sheet_name=sheet, engine="openpyxl", header=None)
    df = df.reset_index(drop=True)
    print("\n=== shape ===")
    print(df.shape)
    print("\n=== first", min(nrows, len(df)), "rows (no header) ===\n")
    # print rows truncated for readability
    print(df.head(nrows).to_string(index=True, max_colwidth=80))
    print("\n=== as-read columns (numbers since header=None) ===")
    print(list(df.columns))
    print("\n=== Candidate header rows (first 15 rows) ===")
    max_check = min(15, len(df))
    for i in range(max_check):
        row_vals = [ (str(x).strip() if (x is not None and not (isinstance(x,float) and pd.isna(x))) else "") for x in df.iloc[i].tolist() ]
        # show preview: join non-empty items, limit length
        joined = " | ".join([v if len(v) < 80 else v[:77]+"..." for v in row_vals if v!=""])
        print(f"ROW {i+1:02d}: {joined}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inspect excel sheet to find header row (reads without header).")
    parser.add_argument("path", help="Path to excel file (relative or absolute)")
    parser.add_argument("sheet", help="Sheet name (string) or index (0-based)")
    parser.add_argument("--rows", type=int, default=20, help="How many rows to print")
    args = parser.parse_args()
    p = Path(args.path)
    if not p.exists():
        print("File not found:", p)
        raise SystemExit(2)
    inspect(p, args.sheet, nrows=args.rows)
