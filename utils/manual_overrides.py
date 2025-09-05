
from __future__ import annotations
import json, os
from typing import Dict, Any

DEFAULT_EXPECTED_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "expected_fields.json")

def load_overrides(path: str = DEFAULT_EXPECTED_PATH) -> Dict[str, Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_overrides(data: Dict[str, Dict[str, Any]], path: str = DEFAULT_EXPECTED_PATH) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
