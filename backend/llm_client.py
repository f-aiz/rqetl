import os
import json
import requests

HF_KEY = os.getenv("HF_API_KEY")
if not HF_KEY:
    raise RuntimeError("Missing HF_API_KEY environment variable")

# FREE MODEL that works
HF_MODEL_URL = "https://api-inference.huggingface.co/models/HuggingFaceH4/zephyr-7b-beta"

def call_llm(prompt: str, model_hint=None, timeout_sec=60):
    """
    Calls a FREE HuggingFace text generation model.
    """

    headers = {
        "Authorization": f"Bearer {HF_KEY}",
        "Content-Type": "application/json"
    }

    data = {
        "inputs": prompt,
        "parameters": {
            "max_new_tokens": 512,
            "temperature": 0.2
        }
    }

    try:
        resp = requests.post(HF_MODEL_URL, headers=headers, json=data, timeout=timeout_sec)
        resp.raise_for_status()

        json_resp = resp.json()

        # HF returns a list like:
        # [{"generated_text": "..."}]
        generated = json_resp[0]["generated_text"]

        # we EXPECT the model to output JSON → parse it
        return json.loads(generated)

    except Exception as e:
        raise RuntimeError(f"HuggingFace LLM call failed: {e}")
