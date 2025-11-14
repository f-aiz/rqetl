# tools/extract_profile.py
import json
import sys
from pathlib import Path

def truncate_list(l, n=5):
    return l[:n] + (["... (truncated)"] if len(l) > n else [])

def truncate_dict(d, n=20):
    out = {}
    for i, (k,v) in enumerate(d.items()):
        if i >= n:
            out["..."] = f"... {len(d)-n} more columns"
            break
        out[k] = v
    return out

def main(p):
    p = Path(p)
    if not p.exists():
        print(f"File not found: {p}")
        sys.exit(2)
    j = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for k in ("file","sheet","header_row_1_indexed","header_row_zero_indexed","chosen_score","notes"):
        if k in j:
            out[k] = j[k]
    if "headers" in j:
        out["headers_count"] = len(j.get("headers", []))
        out["headers_sample"] = j.get("headers", [])[:50]  # show up to 50 header names
    if "samples" in j:
        out["samples"] = truncate_list(j.get("samples", []), n=5)
    if "column_stats" in j:
        out["column_stats_preview"] = truncate_dict(j.get("column_stats", {}), n=20)
    if "raw_preview" in j:
        out["raw_preview_rows"] = truncate_list(j.get("raw_preview", []), n=5)
    # metadata fallback
    for k in ("file","rows","readable"):
        if k in j:
            out[k] = j[k]
    print(json.dumps(out, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python tools/extract_profile.py <path-to-profile.json>")
        sys.exit(1)
    main(sys.argv[1])
