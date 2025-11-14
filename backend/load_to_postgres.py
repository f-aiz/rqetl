#!/usr/bin/env python3
"""
load_to_postgres.py

Usage:
  export DATABASE_URL="postgresql+psycopg2://user:pass@host:5432/db"
  python backend/load_to_postgres.py --csv work/cleaned/salesAUG_AR_cleaned.csv --table ar_invoices --dry-run
  python backend/load_to_postgres.py --csv work/cleaned/salesAUG_AR_cleaned.csv --table ar_invoices --commit

Notes:
 - Requires sqlalchemy and psycopg2-binary.
 - For upserts you'll need to adapt this to include primary key and ON CONFLICT logic (not included here).
"""
import argparse
import os
import pandas as pd
from sqlalchemy import create_engine, text
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

def get_db_engine():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL environment variable not set")
    engine = create_engine(db_url, future=True)
    return engine

def infer_sql_types(df: pd.DataFrame):
    # pandas->sql dtype mapping lightweight approach
    from sqlalchemy import Integer, Float, String, DateTime, Boolean
    dtype_map = {}
    for col in df.columns:
        ser = df[col].dropna()
        if ser.empty:
            dtype_map[col] = String
            continue
        sample = ser.iloc[0]
        if pd.api.types.is_integer_dtype(ser) or isinstance(sample, int):
            dtype_map[col] = Integer
        elif pd.api.types.is_float_dtype(ser) or isinstance(sample, float):
            dtype_map[col] = Float
        elif pd.api.types.is_datetime64_any_dtype(ser) or isinstance(sample, str) and "T" in str(sample):
            dtype_map[col] = DateTime
        else:
            dtype_map[col] = String
    return dtype_map

def load_csv_to_table(csv_path: Path, table_name: str, schema: str = None, if_exists: str = "append", commit=False):
    df = pd.read_csv(csv_path)
    logging.info("CSV loaded, rows=%d cols=%d", df.shape[0], df.shape[1])

    engine = get_db_engine()
    if not commit:
        logging.info("Dry-run mode; would write %d rows to table %s.%s", df.shape[0], schema or "", table_name)
        return {"status": "dry-run", "rows": int(df.shape[0]), "table": table_name}

    # write using pandas.to_sql (simple path); for production use migrations and upsert logic
    with engine.begin() as conn:
        df.to_sql(table_name, con=conn, if_exists=if_exists, index=False)
    logging.info("Wrote %d rows to %s", df.shape[0], table_name)
    return {"status": "committed", "rows": int(df.shape[0]), "table": table_name}

def cli():
    parser = argparse.ArgumentParser(description="Load cleaned CSV to Postgres (dry-run or commit).")
    parser.add_argument("--csv", required=True, help="Path to cleaned CSV")
    parser.add_argument("--table", required=True, help="Destination table name")
    parser.add_argument("--schema", default=None, help="DB schema (optional)")
    parser.add_argument("--if-exists", default="append", choices=["append","replace","fail"], help="Behavior if table exists")
    parser.add_argument("--commit", action="store_true", help="Actually write to DB (default is dry-run)")
    args = parser.parse_args()

    csv_path = Path(args.csv)
    if not csv_path.exists():
        print("CSV not found:", csv_path)
        return

    commit = args.commit
    res = load_csv_to_table(csv_path, args.table, schema=args.schema, if_exists=args.if_exists, commit=commit)
    print(res)

if __name__ == "__main__":
    cli()
