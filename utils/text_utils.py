# utils/text_utils.py

import re
from typing import Dict
from utils.patterns import PATTERNS

_KV_PATTERN = re.compile(r"^\s*([^:\n]{2,60}?)\s*[:\-]\s*(.+)$")

def extract_key_value_pairs(text: str) -> Dict[str, str]:
    """
    Extracts key-value pairs from raw text using colon/hyphen format.
    Example: "Invoice No: 12345" -> {"Invoice No": "12345"}
    """
    results = {}
    for line in text.splitlines():
        match = _KV_PATTERN.match(line.strip())
        if match:
            key, value = match.groups()
            results[key.strip()] = value.strip()
    return results

def extract_fields_with_patterns(text: str) -> Dict[str, str]:
    """
    Uses predefined patterns from PATTERNS to extract field values.
    Returns a dictionary of field -> extracted value.
    """
    results = {}
    for field, pattern in PATTERNS.items():
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            results[field] = match.group(1).strip()
    return results
