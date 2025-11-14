"""
Local runner for llm_unify_executor using FREE HuggingFace models.
Loads both llm_unify_executor.py and llm_client.py dynamically from file.
"""

import os
import json
import argparse
import importlib.util
import importlib.machinery
from pathlib import Path


# -------------------------------------------------------------------
# Dynamic module loader
# -------------------------------------------------------------------
def load_module_from_path(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# -------------------------------------------------------------------
# Load llm_client + llm_unify_executor
# -------------------------------------------------------------------
def load_llm_client():
    client_path = Path("backend/llm_client.py").resolve()
    if not client_path.exists():
        raise FileNotFoundError("backend/llm_client.py not found")
    return load_module_from_path("llm_client_local", client_path)


def load_executor():
    exec_path = Path("backend/llm_unify_executor.py").resolve()
    if not exec_path.exists():
        raise FileNotFoundError("backend/llm_unify_executor.py not found")
    return load_module_from_path("executor_local", exec_path)


# -------------------------------------------------------------------
# Minimal fake XCom
# -------------------------------------------------------------------
class FakeTI:
    def __init__(self):
        self.xc = {}

    def xcom_push(self, key=None, value=None):
        self.xc[key] = value

    def xcom_pull(self, key=None, task_ids=None):
        return self.xc.get(key)


# -------------------------------------------------------------------
# Discover cleaned CSV/parquet files
# -------------------------------------------------------------------
def discover_cleaned_files():
    cleaned = {}

    cleaned_dir = Path("work/cleaned")
    if not cleaned_dir.exists():
        raise FileNotFoundError("work/cleaned/ directory does not exist")

    for p in cleaned_dir.iterdir():
        if p.suffix.lower() not in {".csv", ".parquet"}:
            continue
        key = p.stem.replace("_cleaned", "")
        cleaned[key] = str(p.resolve())

    return cleaned


# -------------------------------------------------------------------
# MAIN
# -------------------------------------------------------------------
def main(run_id):
    print("\n=== LOCAL LLM UNIFY RUNNER ===\n")

    # Load modules dynamically
    llm_client = load_llm_client()
    executor = load_executor()

    # Load packet file
    packet_path = Path("work/llm_packets/llm_packet_local_run.json")
    if not packet_path.exists():
        raise FileNotFoundError("work/llm_packets/llm_packet_local_run.json not found")

    print(f"🔹 Using packet: {packet_path}")

    packet = json.loads(packet_path.read_text())

    # CALL FREE HUGGINGFACE MODEL
    print("\n🔹 Calling FREE HuggingFace LLM (Mistral-7B-Instruct)...\n")

    plan = llm_client.call_llm(
        json.dumps(packet, indent=2),
        timeout_sec=60
    )

    print("✔ Received plan from LLM.\n")

    # Build fake TaskInstance
    ti = FakeTI()
    ti.xcom_push("llm_packet_path", str(packet_path))
    ti.xcom_push("run_id", run_id)
    ti.xcom_push("llm_plan", plan)

    # Load cleaned files 
    cleaned_files = discover_cleaned_files()
    if not cleaned_files:
        raise RuntimeError("No cleaned files found in work/cleaned/")

    print("🔹 Cleaned files discovered:")
    for k, v in cleaned_files.items():
        print(f"  - {k}: {v}")

    ti.xcom_push("cleaned_paths", cleaned_files)
    ti.xcom_push("cleaned_paths_map", list(cleaned_files.values()))

    context = {"task_instance": ti}

    # Run the unify transform
    result = executor.llm_unify_transform(**context)

    print("\n=== FINAL RESULT ===")
    print(json.dumps(result, indent=2))

    print("\nOutput stored at:", result["final_dataset"])
    print("\nValidation report:", json.dumps(result["validation"], indent=2))


# -------------------------------------------------------------------
# Entry
# -------------------------------------------------------------------
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run_id", default="local_run")
    args = ap.parse_args()

    main(args.run_id)
