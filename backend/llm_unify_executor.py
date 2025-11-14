import os
import json
import pandas as pd
import numpy as np
from pathlib import Path
import logging
import uuid
import importlib.util
import importlib.machinery

LOG = logging.getLogger("llm_unify_executor")
LOG.setLevel(logging.INFO)

# -------------------------------------------------------------------
# Dynamically load llm_client.py from backend folder
# -------------------------------------------------------------------
EXEC_DIR = Path(__file__).resolve().parent
CLIENT_PATH = EXEC_DIR / "llm_client.py"

loader = importlib.machinery.SourceFileLoader("llm_client_local", str(CLIENT_PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
llm_client = importlib.util.module_from_spec(spec)
loader.exec_module(llm_client)

call_llm_model = llm_client.call_llm


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------
def _load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_json(obj, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)

def _safe_read(path: str):
    if path.endswith(".csv"):
        return pd.read_csv(path)
    elif path.endswith(".xlsx"):
        return pd.read_excel(path)
    elif path.endswith(".parquet"):
        return pd.read_parquet(path)
    else:
        return pd.read_csv(path)

def _safe_write(df, path: str):
    df.to_csv(path, index=False)


# -------------------------------------------------------------------
# Column operations
# -------------------------------------------------------------------
def apply_column_ops(df: pd.DataFrame, column_ops: dict) -> pd.DataFrame:
    for col, ops in column_ops.items():
        if col not in df.columns:
            continue

        # CAST
        if "cast" in ops:
            target = ops["cast"]
            try:
                if target == "datetime":
                    df[col] = pd.to_datetime(df[col], errors="coerce")
                elif target == "integer":
                    df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
                elif target == "float":
                    df[col] = pd.to_numeric(df[col], errors="coerce")
                else:
                    df[col] = df[col].astype(str)
            except Exception as e:
                LOG.error(f"Cast failed for {col}: {e}")

        # NORMALIZE
        if "normalize" in ops:
            rule = ops["normalize"]
            try:
                if rule == "trim":
                    df[col] = df[col].astype(str).str.strip()
                elif rule == "lower":
                    df[col] = df[col].astype(str).str.lower()
                elif rule == "upper":
                    df[col] = df[col].astype(str).str.upper()
            except Exception as e:
                LOG.error(f"Normalize failed for {col}: {e}")

        # FILL MISSING
        if "fill_missing" in ops:
            strategy = ops["fill_missing"]
            try:
                if strategy == "median":
                    df[col] = df[col].fillna(df[col].median())
                elif strategy == "mode":
                    mode = df[col].mode()
                    df[col] = df[col].fillna(mode[0] if len(mode) else None)
                elif isinstance(strategy, (str, int, float)):
                    df[col] = df[col].fillna(strategy)
            except Exception as e:
                LOG.error(f"Fill missing failed for {col}: {e}")

    return df


# -------------------------------------------------------------------
# Apply operations to a cleaned file
# -------------------------------------------------------------------
def process_single_file(path: str, ops: dict) -> pd.DataFrame:
    df = _safe_read(path)

    rename_map = ops.get("rename_map", {})
    if rename_map:
        df = df.rename(columns=rename_map)

    column_ops = ops.get("column_ops", {})
    df = apply_column_ops(df, column_ops)

    return df


# -------------------------------------------------------------------
# Align and concatenate multiple cleaned files
# -------------------------------------------------------------------
def align_and_concat(dfs: list, unified_schema: dict) -> pd.DataFrame:
    target_cols = list(unified_schema.keys())
    aligned = []

    for df in dfs:
        for col in target_cols:
            if col not in df.columns:
                df[col] = pd.NA
        aligned.append(df[target_cols])

    return pd.concat(aligned, ignore_index=True)


# -------------------------------------------------------------------
# Main LLM unify function
# -------------------------------------------------------------------
def llm_unify_transform(**context):
    ti = context["task_instance"]

    # --- Load LLM packet ---
    packet_path = ti.xcom_pull(key="llm_packet_path")
    if not packet_path:
        raise RuntimeError("llm_packet_path missing in XCom")

    packet = _load_json(packet_path)

    run_id = ti.xcom_pull(key='run_id') or packet.get("run_id") or uuid.uuid4().hex
    LOG.info(f"llm_unify_transform starting run_id={run_id}")

    # --- Build prompt + call LLM ---
    prompt = json.dumps(packet, indent=2)
    plan = call_llm_model(prompt, model_hint=None)

    unified_schema = plan.get("unified_schema", {})
    ops = plan.get("operations", {})

    # --- Load cleaned files from XCom ---
    cleaned_paths = ti.xcom_pull(key="cleaned_paths")

    if not cleaned_paths:
        raise RuntimeError("cleaned_paths missing in XCom")

    processed_dfs = []

    for key, path in cleaned_paths.items():
        LOG.info(f"Processing cleaned file: {path}")
        df = process_single_file(path, ops)
        processed_dfs.append(df)

    # --- Unify ---
    final_df = align_and_concat(processed_dfs, unified_schema)

    # --- Output ---
    out_dir = Path("work/unified")
    out_dir.mkdir(parents=True, exist_ok=True)
    final_path = out_dir / f"unified_{run_id}.csv"
    final_df.to_csv(final_path, index=False)

    # --- Validation ---
    validation = {
        "rows": len(final_df),
        "columns": list(final_df.columns)
    }

    ti.xcom_push(key="final_dataset_path", value=str(final_path))
    ti.xcom_push(key="validation_report", value=validation)

    return {
        "final_dataset": str(final_path),
        "validation": validation
    }
