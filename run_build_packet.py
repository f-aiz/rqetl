import json
import glob
from llm_packet_builder import build_packet_from_profiles, save_packet

# 1. Find all schema profiles generated earlier
profile_paths = glob.glob("work/schemas/profile_*.json")

if not profile_paths:
    print("No profile_*.json files found in work/schemas/. Run the upload + inspect step first.")
    exit()

# 2. Build the packet dict
packet = build_packet_from_profiles(profile_paths, sample_row_limit=20, run_id="local_run")

# 3. Save to work/llm_payload.json instead of /tmp (so it's visible)
save_path = "work/llm_payload.json"
with open(save_path, "w", encoding="utf-8") as f:
    json.dump(packet, f, indent=2)

print(f"LLM packet built and saved to: {save_path}")
print(f"Files included: {len(packet['files'])}")
