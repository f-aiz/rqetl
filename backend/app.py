# backend/app.py
from fastapi.encoders import jsonable_encoder
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
import os
import json
import uuid
from pathlib import Path
from datetime import datetime

from backend.utils import validate_excel, generate_schema_profiles

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = BASE_DIR / "source_data"
REPORTS_DIR = BASE_DIR / "work" / "reports"
SCHEMAS_DIR = BASE_DIR / "work" / "schemas"

for d in (SOURCE_DIR, REPORTS_DIR, SCHEMAS_DIR):
    os.makedirs(d, exist_ok=True)

app = FastAPI(title="Retail ETL: Validate & Inspect")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"msg": "Retail ETL validate + inspect service. POST /upload with an .xlsx file."}


@app.post("/upload")
async def upload_excel(file: UploadFile = File(...)):
    """
    Upload an Excel file. Runs validate_excel and generates per-sheet schema profiles
    (written into work/schemas/). Returns schema_profile file paths + validation summary.
    """
    filename = file.filename
    if not filename or not filename.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Only .xlsx / .xls files supported")

    unique_name = f"{uuid.uuid4().hex}_{Path(filename).name}"
    saved_path = SOURCE_DIR / unique_name

    try:
        # stream-safe write (read contents in async-friendly way)
        contents = await file.read()
        with saved_path.open("wb") as out_f:
            out_f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {e}")
    finally:
        # ensure file closed
        try:
            await file.close()
        except Exception:
            pass

    # Run heavy/IO-bound functions off the event loop
    try:
        validation = await run_in_threadpool(validate_excel, str(saved_path))
    except Exception as e:
        validation = {"file": str(saved_path), "readable": False, "errors": [f"validation_failed: {e}"]}

    try:
        schema_profile_paths = await run_in_threadpool(
            generate_schema_profiles,
            str(saved_path),
            SCHEMAS_DIR,
            10,  # max_header_search
            5,   # sample_n
            10   # raw_preview_rows
        )
    except Exception as e:
        schema_profile_paths = []
        # write an error profile file for debugging
        err_path = SCHEMAS_DIR / f"profile_error_{Path(saved_path).stem}_{uuid.uuid4().hex}.json"
        with err_path.open("w", encoding="utf-8") as fh:
            json.dump({"file": str(saved_path), "error": str(e)}, fh, indent=2)
        schema_profile_paths.append(str(err_path))

    # Normalize schema paths to be relative to BASE_DIR for easier frontend fetching
    rel_schema_paths = [str(Path(p).resolve()) for p in schema_profile_paths]

    summary = {
        "file": str(saved_path.name),
        "rows": validation.get("row_count"),
        "readable": validation.get("readable"),
        "warnings": validation.get("warnings", []),
        "errors": validation.get("errors", []),
        "schema_profiles": rel_schema_paths
    }

    # write summary file
    summary_out = REPORTS_DIR / f"summary_{unique_name}.json"
    with summary_out.open("w", encoding="utf-8") as f:
        json.dump(summary, f, default=str, indent=2)

    response = {
        "saved_file": str(saved_path),
        "summary_json": str(summary_out),
        "validation": validation,
        "schema_profiles": rel_schema_paths
    }

    return JSONResponse(jsonable_encoder(response))


# Listing endpoints

def _list_files(folder: Path, pattern="*.json"):
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files:
        try:
            mtime = p.stat().st_mtime
            out.append({
                "name": p.name,
                "path": str(p.resolve()),
                "modified": datetime.fromtimestamp(mtime).isoformat()
            })
        except Exception:
            out.append({"name": p.name, "path": str(p.resolve()), "modified": None})
    return out


@app.get("/schemas/list")
def list_schemas():
    return _list_files(SCHEMAS_DIR, pattern="profile_*.json")


@app.get("/schemas/{name}")
def get_schema(name: str):
    p = SCHEMAS_DIR / name
    if not p.exists():
        raise HTTPException(status_code=404, detail="schema profile not found")
    return FileResponse(str(p), media_type="application/json")


@app.get("/summaries/list")
def list_summaries():
    return _list_files(REPORTS_DIR, pattern="summary_*.json")


@app.get("/summaries/{name}")
def get_summary(name: str):
    p = REPORTS_DIR / name
    if not p.exists():
        raise HTTPException(status_code=404, detail="summary not found")
    return FileResponse(str(p), media_type="application/json")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "source_dir": str(SOURCE_DIR.resolve()),
        "schemas_dir": str(SCHEMAS_DIR.resolve()),
        "reports_dir": str(REPORTS_DIR.resolve()),
    }
