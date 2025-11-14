from datetime import datetime, timedelta
from pathlib import Path
import json
import subprocess

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.sensors.filesystem import FileSensor

BASE_DIR = "/path/to/your/project"  # update to your repo path or set via env
SRC_DIR = f"{BASE_DIR}/source_data"
SCHEMAS_DIR = f"{BASE_DIR}/work/schemas"
PAYLOAD = f"{BASE_DIR}/work/llm_payload.json"
MAPPING_OUT = f"{BASE_DIR}/work/mapping_out.json"
CLEAN_OUT = f"{BASE_DIR}/work/cleaned"

default_args = {
    "owner": "etl",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}

def build_payload(**ctx):
    # call the script
    subprocess.run(["python", f"{BASE_DIR}/backend/build_llm_payload.py"], check=True)

def call_llm_mapper(**ctx):
    """
    Placeholder: call external LLM mapping service.
    Replace with your HTTP call or local model invocation. Expect mapping_contract.json-compliant output saved to MAPPING_OUT.
    For now, this task fails if mapping_out.json is not created by the operator that follows.
    """
    # EXAMPLE: if you have an HTTP endpoint, implement call and write mapping_out.json
    # Here we just check that mapping_out.json exists (human/manual step).
    if not Path(MAPPING_OUT).exists():
        raise FileNotFoundError(f"Expected mapping output at {MAPPING_OUT}. Please create or hook this to your LLM step.")

def apply_mapping_dry_run(**ctx):
    # For each source file, run apply_mapping.py in dry-run
    srcs = list(Path(SRC_DIR).glob("*.xlsx"))
    for s in srcs:
        subprocess.run([
            "python", f"{BASE_DIR}/backend/apply_mapping.py",
            "--source", str(s),
            "--mapping", MAPPING_OUT,
            "--out_dir", CLEAN_OUT,
            "--dry-run"
        ], check=True)

def apply_mapping_commit(**ctx):
    srcs = list(Path(SRC_DIR).glob("*.xlsx"))
    for s in srcs:
        subprocess.run([
            "python", f"{BASE_DIR}/backend/apply_mapping.py",
            "--source", str(s),
            "--mapping", MAPPING_OUT,
            "--out_dir", CLEAN_OUT,
            "--commit"
        ], check=True)

with DAG(
    dag_id="etl_llm_map",
    default_args=default_args,
    start_date=datetime(2025, 1, 1),
    schedule_interval=None,
    catchup=False,
    tags=["etl","llm"],
) as dag:

    start = EmptyOperator(task_id="start")

    build_llm_payload = PythonOperator(
        task_id="build_llm_payload",
        python_callable=build_payload
    )

    # placeholder for LLM call — you should replace this with a PythonOperator that calls your LLM API
    call_llm = PythonOperator(
        task_id="call_llm_mapper",
        python_callable=call_llm_mapper
    )

    dry_run = PythonOperator(
        task_id="apply_mapping_dry_run",
        python_callable=apply_mapping_dry_run
    )

    # Pause here for manual approval
    wait_for_approval = BashOperator(
        task_id="wait_for_manual_approval",
        bash_command="echo 'Pause for manual approval: create file work/approval.ok to continue' && sleep 1"
    )

    check_approval_file = FileSensor(
        task_id="check_approval_file",
        filepath=f"{BASE_DIR}/work/approval.ok",
        poke_interval=30,
        timeout=7*24*60*60  # a week
    )

    commit_run = PythonOperator(
        task_id="apply_mapping_commit",
        python_callable=apply_mapping_commit
    )

    # load-to-postgres could be a separate DAG; here it's simplified
    load_to_pg = BashOperator(
        task_id="load_to_postgres",
        bash_command=f"echo 'Run load_to_postgres.py for each cleaned CSV (implement per-table mapping)'"
    )

    end = EmptyOperator(task_id="end")

    start >> build_llm_payload >> call_llm >> dry_run >> wait_for_approval >> check_approval_file >> commit_run >> load_to_pg >> end
