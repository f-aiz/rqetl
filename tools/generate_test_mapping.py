# tools/generate_test_mapping.py
import json
import re
from pathlib import Path

CANON = json.loads(Path("canonical_schema.json").read_text(encoding="utf-8"))
canon_fields = [f["name"] for f in CANON.get("fields", [])]

def score(h, target):
    h2 = re.sub(r"[^a-z0-9]", "", h.lower())
    t2 = re.sub(r"[^a-z0-9]", "", target.lower())
    return 1.0 if h2==t2 else (1.0 if t2 in h2 or h2 in t2 else 0.5 if any(tok in h2 for tok in t2.split("_")) else 0.2)

profiles = list(Path("work/schemas").glob("profile_*.json"))
mappings = []
for p in profiles:
    d = json.loads(p.read_text(encoding="utf-8"))
    filebase = Path(d.get("file","")).name
    sheet = d.get("sheet")
    headers = d.get("headers", [])
    for h in headers:
        best = None
        best_score = 0.0
        for cf in canon_fields:
            s = score(h, cf)
            if s > best_score:
                best = cf
                best_score = s
        mappings.append({
            "source_file": filebase,
            "sheet": sheet,
            "source_col": h,
            "target_col": best if best else "unmapped_"+h,
            "confidence": round(best_score, 2),
            "transformation": "strip" if best else ""
        })

out = {"mappings": mappings, "metadata": {"generated_by": "test-mapper", "generated_at": None}}
Path("work/mapping_out.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print("Wrote work/mapping_out.json with", len(mappings), "mappings")
