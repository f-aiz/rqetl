# backend/build_llm_payload.py
import json
from pathlib import Path

SCHEMAS_DIR = Path("work/schemas")
OUTPUT_PATH = Path("work/llm_payload.json")

def build_llm_payload():
    profiles = []
    for p in sorted(SCHEMAS_DIR.glob("profile_*.json")):
        try:
            with p.open("r", encoding="utf-8") as f:
                profile = json.load(f)
            # keep only compact fields (defensive trimming)
            compact = {
                "file": profile.get("file"),
                "sheet": profile.get("sheet"),
                "header_row_1_indexed": profile.get("header_row_1_indexed"),
                "headers": profile.get("headers"),
                "samples": profile.get("samples"),
                "column_stats": profile.get("column_stats"),
                "raw_preview": profile.get("raw_preview"),
                "chosen_score": profile.get("chosen_score"),
                "notes": profile.get("notes", [])
            }
            profiles.append(compact)
        except Exception as e:
            print(f"Error reading {p}: {e}")

    payload = {
        "schema_profiles": profiles,
        "metadata": {
            "total_profiles": len(profiles),
            "source_files": sorted(list({Path(p['file']).name for p in profiles if p.get('file')})),
            "sheets": sorted(list({p.get('sheet') for p in profiles if p.get('sheet')}))
        }
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print("LLM payload saved to:", OUTPUT_PATH)


if __name__ == "__main__":
    build_llm_payload()
