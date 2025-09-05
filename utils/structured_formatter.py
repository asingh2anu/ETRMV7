"""
Structured formatter that:
- Groups RAW label-preserving key-values into consistent sections.
- Preserves original labels (NO renaming).
- Fills missing values with "(blank)".
- Supports expected-frame merge (extraction overrides expected) from config/expected_fields.json.
- Exposes helpers to:
    * build_structured_map(raw_kv)
    * apply_manual_overrides(grouped, overrides)
    * format_with_overrides(raw_kv, filename, expected_fields_path)      # legacy: applies overrides only
    * merge_with_expected(raw_kv, expected_for_file)                     # flat union + provenance
    * format_with_expected_frame(raw_kv, filename, expected_fields_path) # grouped + provenance
    * complete_extraction_with_expected(raw_kv, expected_for_file)       # flat union + provenance
"""

from __future__ import annotations
from typing import Dict, Any, List, Tuple
import re
import json
import os

# -----------------------------
# Section classification config
# -----------------------------
SECTION_KEYS = {
    "Document Information": [
        r"\b(doc(ument)?\s*type)\b", r"\bbol\b", r"\bshippers?\s*bol", r"\brevision\b",
        r"\border(\s*no\.?| number)\b", r"\breference\b", r"\bharmonized\s*code\b",
        r"\bsales\s*contract\b", r"\bimporter'?s?\s*business\s*number\b", r"\bissue\s*date\b",
        r"\bprinted\b", r"\bpage\b"
    ],
    "Parties Involved": [
        r"\bshipper\b", r"\bconsignee\b", r"\bbuyer\b", r"\bsold\s*to\b", r"\bfreight\s*billing\s*to\b",
        r"\bimporter\b", r"\bexporter\b", r"\bbroker\b", r"\bnotify\s*party\b", r"\bforwarder\b",
        r"\bcustomer\b", r"\blessee\b", r"\bcontact\b", r"\bphone\b", r"\bfax\b", r"\bepa\s*(company)?\s*id\b"
    ],
    "Shipment & Routing": [
        r"\brail\s*car\b", r"\bcontainer\b", r"\btruck\b", r"\bstage/truck/container/rail/seal\b",
        r"\broute\b", r"\brouting\b", r"\bcarrier\b", r"\brr\s*contract\b", r"\bcontract\b",
        r"\borigin\b", r"\bdestination\b", r"\bship\s*date\b", r"\bshipment\s*date\b", r"\bshipped\s*date\b",
        r"\best\.\s*arrival\s*date\b", r"\bdelivery\s*number\b", r"\bdelivery\s*receipt\b",
        r"\bshipping\s*from\b", r"\bshipping\s*to\b", r"\bsold\s*to\b", r"\bshipment\s*no\.?\b",
        r"\bpo\s*number\b", r"\bbol\s*number\b", r"\border\s*number\b", r"\bshipping\s*terms\b"
    ],
    "Product & Hazmat Information": [
        r"\bproduct\b", r"\bproduct\s*code\b", r"\bfuel\b", r"\bapi\s*gravity\b", r"\bdensity\b",
        r"\bun\s*number\b", r"\bhazard\s*class\b", r"\bhazmat\b", r"\berg\b", r"\bplacards?\b",
        r"\bstcc\b", r"\bfuel\s*product\s*designation\b", r"\bhazmat\s*id\b", r"\bhazmat\s*info\b",
        r"\bshippers?\s*certification\b", r"\bcarrier\s*certification\b", r"\bcanada\s*cfr\b"
    ],
    "Weights & Measures": [
        r"\bgross\s*volume\b", r"\bnet\s*volume\b", r"\bgross\s*weight\b", r"\bnet\s*weight\b",
        r"\btotal\s*weight\b", r"\bvolume\b", r"\boutage\b", r"\bload\s*temperature\b",
        r"\btemperature\b", r"\bcubic\s*capacity\b", r"\bdensity\b", r"\bseal\s*number(s)?\b",
        r"\bcompartment\s*number\b", r"\bfreight\s*class\b"
    ],
    "Emergency Contacts": [
        r"\bcanada\s*24h", r"\b24-?hour\b", r"\bchemtrec\b", r"\bcontract\s*ref", r"\berap\b", r"\berap\s*phone\b",
        r"\bemergency\b"
    ],
    "Notes / Misc": [
        r"\bnotes?\b", r"\bremarks?\b", r"\bbuy/sell\s*reason", r"\bstage/truck/container/rail/seal\b"
    ]
}

SECTION_ORDER = [
    "Document Information",
    "Parties Involved",
    "Shipment & Routing",
    "Product & Hazmat Information",
    "Weights & Measures",
    "Emergency Contacts",
    "Notes / Misc"
]

# -----------------------------
# Core helpers
# -----------------------------
def _classify_section(label: str) -> str:
    lbl = label.strip()
    low = lbl.lower()
    for section, patterns in SECTION_KEYS.items():
        for pat in patterns:
            if re.search(pat, low):
                return section
    # Fallback heuristics
    if any(k in low for k in ["address", "shipper", "consignee", "importer", "sold to", "notify"]):
        return "Parties Involved"
    if any(k in low for k in ["weight", "volume", "density", "temperature", "seal", "outage", "capacity"]):
        return "Weights & Measures"
    if any(k in low for k in ["un ", "haz", "stcc", "product", "fuel", "erg"]):
        return "Product & Hazmat Information"
    if any(k in low for k in ["route", "routing", "carrier", "rail", "container", "origin", "destination", "shipment", "shipping", "po number", "bol number"]):
        return "Shipment & Routing"
    return "Document Information"

def _blankify(val: Any) -> str:
    if val is None:
        return "(blank)"
    if isinstance(val, str):
        v = val.strip()
        return v if v else "(blank)"
    # numbers/others
    return str(val)

def build_structured_map(raw_kv: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """
    Build grouped map from RAW key-values.
    Keys are preserved as-is; values normalized to strings with '(blank)' for missing.
    """
    grouped: Dict[str, Dict[str, Any]] = {sec: {} for sec in SECTION_ORDER}
    for k, v in (raw_kv or {}).items():
        if isinstance(k, str) and k.startswith("_"):
            # Skip meta keys like _tables_raw, _normalized etc.
            continue
        sec = _classify_section(k)
        grouped.setdefault(sec, {})
        grouped[sec][k] = _blankify(v)
    # Drop empty sections
    grouped = {sec: fields for sec, fields in grouped.items() if fields}
    return grouped

def apply_manual_overrides(grouped: Dict[str, Dict[str, Any]], overrides: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """
    overrides: flat dict of "Label": "Value" you want to force (preserve label)
    """
    if not overrides:
        return grouped
    out = {sec: dict(fields) for sec, fields in grouped.items()}
    for label, value in (overrides or {}).items():
        sec = _classify_section(label)
        out.setdefault(sec, {})
        out[sec][label] = _blankify(value)
    return out

def format_with_overrides(raw_kv: Dict[str, Any], filename: str, expected_fields_path: str) -> Dict[str, Dict[str, Any]]:
    """
    Legacy behavior: build grouped map from raw and apply per-file overrides (no extraction precedence).
    """
    grouped = build_structured_map(raw_kv)
    # Load overrides JSON and apply for this filename if present
    try:
        with open(expected_fields_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    file_overrides = data.get(filename, {})
    return apply_manual_overrides(grouped, file_overrides)

# -----------------------------
# Expected-frame merge (extraction overrides expected)
# -----------------------------
def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str) and val.strip() in ("", "(blank)"):
        return True
    return False

def merge_with_expected(
    raw_kv: Dict[str, Any],
    expected_for_file: Dict[str, Any]
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Frame-first merge (flat map):
      keys = expected ∪ raw
      precedence = extraction (if non-empty) > expected (if non-empty) > "(blank)"
    Returns (merged_map, provenance) where provenance[k] ∈ {"extraction","expected","blank"}.
    """
    merged: Dict[str, Any] = {}
    prov: Dict[str, str] = {}
    all_keys = set()
    if isinstance(expected_for_file, dict):
        all_keys |= set(expected_for_file.keys())
    if isinstance(raw_kv, dict):
        all_keys |= set(raw_kv.keys())

    for k in sorted(all_keys):
        raw_val = raw_kv.get(k) if isinstance(raw_kv, dict) else None
        exp_val = expected_for_file.get(k) if isinstance(expected_for_file, dict) else None

        if not _is_missing(raw_val):
            merged[k] = raw_val
            prov[k] = "extraction"
        elif not _is_missing(exp_val):
            merged[k] = exp_val
            prov[k] = "expected"
        else:
            merged[k] = "(blank)"
            prov[k] = "blank"

    return merged, prov

def format_with_expected_frame(
    raw_kv: Dict[str, Any],
    filename: str,
    expected_fields_path: str
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """
    Loads expected_fields.json, gets the frame for 'filename', merges with raw using extraction precedence,
    then groups into sections via build_structured_map. Returns (grouped_mapping, provenance).
    """
    try:
        with open(expected_fields_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    expected_for_file = data.get(filename, {}) if isinstance(data, dict) else {}
    merged, prov = merge_with_expected(raw_kv or {}, expected_for_file or {})
    grouped = build_structured_map(merged)
    return grouped, prov

def complete_extraction_with_expected(
    raw_kv: Dict[str, Any],
    expected_for_file: Dict[str, Any]
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Returns a *flat* completed extraction using the same union+precedence as merge_with_expected.
    Useful for exposing a completed raw map alongside provenance.
    """
    return merge_with_expected(raw_kv or {}, expected_for_file or {})
