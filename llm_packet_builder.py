# llm_packet_builder.py (patched for your profile format)
import json
import os
from typing import List, Dict, Any, Union
import pandas as pd

DEFAULT_SAMPLE_ROWS = 20
PACKETS_DIR = "work/llm_packets"   # changed from /tmp

def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def normalize_dtype_from_sample(val):
    """Infer dtype from a sample value."""
    if val is None:
        return "string"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "float"
    # date-like?
    s = str(val)
    if "T" in s and "-" in s:
        return "datetime"
    return "string"

def convert_your_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert YOUR profile format into LLM team expected format.
    """

    # file path
    path = profile.get("file")
    file_name = os.path.basename(path) if path else "unknown"

    # columns from header row
    header_list = profile.get("headers", [])
    columns = {}

    # Infer dtypes from first sample row
    sample_rows = profile.get("samples", [])
    first_sample = sample_rows[0] if sample_rows else {}

    for col in header_list:
        # dtype guess from sample if exists
        sample_val = first_sample.get(col)
        dtype = normalize_dtype_from_sample(sample_val)
        columns[col] = {"dtype": dtype, "null_count": 0}

    # convert samples to serializable sample_rows
    safe_samples = []
    for row in sample_rows[:DEFAULT_SAMPLE_ROWS]:
        safe_row = {k: (None if str(v) == "NaN" else v) for k, v in row.items()}
        safe_samples.append(safe_row)

    return {
        "file_name": file_name,
        "path": path,
        "sheet": profile.get("sheet"),
        "row_count": None,              # your profile doesn't contain row counts
        "columns": columns,
        "sample_rows": safe_samples
    }

def build_packet_from_profiles(profiles: List[Union[str, Dict[str, Any]]],
                               sample_row_limit: int = DEFAULT_SAMPLE_ROWS,
                               run_id: str = None,
                               business_constraints: Dict[str, Any] = None) -> Dict[str, Any]:

    packet = {
        "run_id": run_id,
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "files": [],
        "global_summary": {
            "num_files": 0,
            "total_rows_known": None
        },
        "business_constraints": business_constraints or {}
    }

    for pr in profiles:
        # load JSON if string path
        if isinstance(pr, str):
            pr = _read_json(pr)

        normalized = convert_your_profile(pr)
        packet["files"].append(normalized)
        packet["global_summary"]["num_files"] += 1

    return packet

def save_packet(packet: Dict[str, Any], run_id: str) -> str:
    os.makedirs(PACKETS_DIR, exist_ok=True)
    path = os.path.join(PACKETS_DIR, f"llm_packet_{run_id}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(packet, f, indent=2, ensure_ascii=False)
    return path

# simple script mode
if __name__ == "__main__":
    import glob
    profiles = glob.glob("work/schemas/*.json")
    packet = build_packet_from_profiles(profiles, run_id="local_run")
    out = save_packet(packet, "local_run")
    print("\nLLM payload built:")
    print(out)
