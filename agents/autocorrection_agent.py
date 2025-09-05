# agents/autocorrection_agent.py
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# =============================================================================
# Robust AutoGen import + shim (works across versions, or without AutoGen)
# =============================================================================

ConversableAgent = None  # type: ignore

try:
    # Newer AutoGen (0.2+)
    from autogen.agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore
    ConversableAgent = _CA
except Exception:
    try:
        # Older AutoGen path
        from autogen.agentchat import ConversableAgent as _CA  # type: ignore
        ConversableAgent = _CA
    except Exception:
        try:
            # Some forks
            from autogen_core import ConversableAgent as _CA  # type: ignore
            ConversableAgent = _CA
        except Exception:
            ConversableAgent = None  # not available


class _ShimConversableAgent:
    """
    Minimal agent that mimics AutoGen's 'generate_reply' so the pipeline runs
    even if AutoGen isn't installed. Returns JSON in {"content": "..."} shape.
    """
    def __init__(self, name: str, human_input_mode: str = "NEVER", **_: Any) -> None:
        self.name = name
        self.human_input_mode = human_input_mode

    def generate_reply(self, messages: List[Dict[str, Any]] | None = None, **_: Any) -> Dict[str, Any]:
        term = ""
        if messages:
            last = messages[-1]
            if isinstance(last, dict):
                term = str(last.get("content", "")).strip()
            else:
                term = str(last).strip()
        fixed, conf, note = correct_field(term)
        out = {
            "original": term,
            "corrected": fixed,
            "confidence": round(conf, 2),
            "type": "field",
            "note": note,
        }
        return {"content": json.dumps(out)}

    def register_reply(self, *_, **__):
        return None


def _make_agent(**kwargs: Any):
    """Return a real AutoGen agent if available; otherwise the shim."""
    if ConversableAgent is not None:
        try:
            return ConversableAgent(name="AutoCorrectionAgent", human_input_mode="NEVER", **kwargs)
        except TypeError:
            return ConversableAgent(name="AutoCorrectionAgent", human_input_mode="NEVER")
    return _ShimConversableAgent(name="AutoCorrectionAgent", human_input_mode="NEVER")


# =============================================================================
# Fuzzy matching (prefer rapidfuzz; fallback to fuzzywuzzy if needed)
# =============================================================================

try:
    from rapidfuzz import process as rf_process, fuzz as rf_fuzz  # type: ignore
    _USE_RAPIDFUZZ = True
except Exception:
    _USE_RAPIDFUZZ = False
    try:
        from fuzzywuzzy import process as fw_process, fuzz as fw_fuzz  # type: ignore
    except Exception:
        fw_process = fw_fuzz = None  # type: ignore


def _extract_one(query: str, choices: List[str]) -> Optional[Tuple[str, int]]:
    """Version-agnostic extractOne that returns (best, score) or None."""
    if _USE_RAPIDFUZZ:
        res = rf_process.extractOne(query, choices, scorer=rf_fuzz.WRatio)
        if res:
            return res[0], int(res[1])
        return None
    if fw_process:
        res = fw_process.extractOne(query, choices, scorer=fw_fuzz.WRatio)  # type: ignore
        if res:
            return res[0], int(res[1])
        return None
    return None


# =============================================================================
# Chroma suggestion import (graceful fallback if missing)
# =============================================================================

def _noop_suggest_correction(field: str, candidate_value: str, k: int = 3):
    return None

try:
    from agents.chroma_store import suggest_correction  # type: ignore
except Exception:
    try:
        from utils.chroma_store import suggest_correction  # type: ignore
    except Exception:
        suggest_correction = _noop_suggest_correction  # type: ignore


# =============================================================================
# Domain normalizers + regex helpers (NEW)
# =============================================================================

PRODUCT_ALIASES = {
    # Correct typos & codes to canonical
    "RENEWAL DISEL": "Renewable Diesel",
    "RENEWAL DIESEL": "Renewable Diesel",
    "RENEWABLE DISEL": "Renewable Diesel",
    "RENEWABLE DIESEL": "Renewable Diesel",
    "RD99": "Renewable Diesel",
    "RD99C": "Renewable Diesel",
    "RD-99": "Renewable Diesel",
}

UN_TO_COMMON_NAME = {
    "UN1202": "Diesel Fuel / Gas Oil",
}

HAZARD_CLASS_CANON = {
    "CLASS3": "Class 3 (Flammable liquids)",
    "CLASS 3": "Class 3 (Flammable liquids)",
}

MOT_ALIASES = {
    "RAILCAR": "Rail Car",
    "RAIL CAR": "Rail Car",
    "TRUCK": "Truck",
    "ROAD": "Truck",
    "VESSEL": "Vessel",
}

LABEL_NOISE = re.compile(
    r"^(?:Batch\s*#\s*:\s*|Stage\s*|Truck ID|Container ID|Rail Car ID|Seal Number|Delivery Number|Load Temperature\s*:.*)$",
    re.IGNORECASE,
)

def _canon(s: Optional[str]) -> Optional[str]:
    if not s:
        return s
    s2 = re.sub(r"\s+", " ", s.strip())
    return s2 if s2 else None

def _normalize_date(any_date: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Try common formats → ISO YYYY-MM-DD. Returns (iso, note)."""
    if not any_date:
        return None, None
    s = any_date.strip()
    fmts = ["%d-%m-%Y", "%m-%d-%Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"]
    for f in fmts:
        try:
            dt = datetime.strptime(s, f)
            return dt.strftime("%Y-%m-%d"), f"normalized_from:{f}"
        except Exception:
            pass
    m = re.match(r"^(\d{2})-(\d{2})-(\d{4})$", s)
    if m:
        d, mth, y = m.groups()
        try:
            dt = datetime.strptime(f"{d}-{mth}-{y}", "%d-%m-%Y")
            return dt.strftime("%Y-%m-%d"), "normalized_from:DD-MM-YYYY"
        except Exception:
            pass
    return None, None

def _extract_first_id(text: Optional[str]) -> Optional[str]:
    """Pulls likely ID like CRM-0625-BUR, alnum with dashes/underscores."""
    if not text:
        return None
    m = re.search(r"[A-Z0-9]{2,}(?:[-_][A-Z0-9]{2,}){0,3}", text, re.IGNORECASE)
    return m.group(0) if m else None

def _parse_weight_block(s: Optional[str]) -> Tuple[Optional[float], Optional[str]]:
    if not s:
        return None, None
    m = re.search(r"([0-9][0-9,]*\.?\d*)\s*(LB|LBS|KG|MT|TONS?)\b", s, re.IGNORECASE)
    if not m:
        return None, None
    val = float(m.group(1).replace(",", ""))
    unit = m.group(2).upper()
    unit = "LB" if unit in ("LB", "LBS") else unit
    return val, unit

def _parse_temperature(s: Optional[str]) -> Tuple[Optional[float], Optional[str]]:
    if not s:
        return None, None
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*([FC])\b", s, re.IGNORECASE)
    if not m:
        return None, None
    val = float(m.group(1))
    unit = m.group(2).upper()
    return val, unit

def _normalize_product(prod: Optional[str], un: Optional[str]) -> Tuple[Optional[str], str]:
    if not prod:
        return None, "no_product"
    key = prod.strip().upper()
    if key in PRODUCT_ALIASES:
        canon = PRODUCT_ALIASES[key]
    else:
        if re.match(r"^RD99[A-Z]?$", key):
            canon = "Renewable Diesel"
        else:
            canon = prod.strip().title()
    if un and un.upper() in UN_TO_COMMON_NAME:
        return canon, f"alias_map;un_hint:{UN_TO_COMMON_NAME[un.upper()]}"
    return canon, "alias_map"

def _normalize_hazard(h: Optional[str]) -> Optional[str]:
    if not h:
        return None
    key = h.replace(" ", "").upper()
    return HAZARD_CLASS_CANON.get(key, h.title())

def _normalize_mot(mot: Optional[str]) -> Optional[str]:
    if not mot:
        return None
    key = mot.strip().upper()
    return MOT_ALIASES.get(key, mot.title())


# =============================================================================
# Chroma-driven autocorrect (vector KB)
# =============================================================================

def autocorrect(field: str, candidate_value: str, threshold: float = 0.25) -> Tuple[str, Optional[dict]]:
    """
    Use Chroma 'feedback_kb' to autocorrect a value.
    Returns (final_value, debug_info). If smallest distance <= threshold, replace.
    """
    res = suggest_correction(field, candidate_value, k=3)
    if not res or not res.get("metadatas"):
        return candidate_value, None

    dists = res.get("distances") or [[]]
    metas = res["metadatas"][0]
    if not metas:
        return candidate_value, None

    best_idx = 0
    best_dist = dists[0][best_idx] if dists and dists[0] else 1.0
    best = metas[best_idx]

    if best and best_dist <= threshold:
        corrected = best.get("correct", candidate_value)
        debug = {"matched_wrong": best.get("wrong"), "correct": corrected, "distance": best_dist}
        return corrected, debug
    return candidate_value, None


# =============================================================================
# Local JSON KB (deterministic mappings & fallbacks)
# =============================================================================

# ✅ FIXED: map RD99C and variants to canonical "Renewable Diesel"
PRODUCT_VALUE_MAP: Dict[str, str] = {
    r"\bRD99C\b": "Renewable Diesel",
    r"\bRD99\b": "Renewable Diesel",
    r"\bRD-99\b": "Renewable Diesel",
    r"\bRENEWAL\s+DISE?L\b": "Renewable Diesel",
    r"\bRENEWABLE\s+DISE?L\b": "Renewable Diesel",
}

def _kb_file_path() -> str:
    base = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.normpath(os.path.join(base, "..", "data"))
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "autocorrect_kb.json")

KB_FILE = _kb_file_path()

def load_kb() -> dict:
    if os.path.exists(KB_FILE):
        try:
            with open(KB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    else:
        data = {}
    data.setdefault("fields", {})
    data.setdefault("values", {})
    data.setdefault("product_map", {})
    return data

def save_kb(kb: dict) -> None:
    with open(KB_FILE, "w", encoding="utf-8") as f:
        json.dump(kb, f, indent=2, ensure_ascii=False)

CORRECTION_KB = load_kb()

CANONICAL_FIELDS = [
    "Product", "Origin", "Destination", "Shipper",
    "BOL Number", "BOL Date", "MOT", "Ship To",
    "ConsigneeNameAddress", "ShipperNameAddress", "CarrierName",
    "InvoiceNumber", "LoadDate", "BillOfLadingDate",
]

KNOWN_VALUES: Dict[str, List[str]] = {
    # Optional curated lists per field for fuzzy value correction
}

def _kb_get_product_map() -> dict:
    return CORRECTION_KB.setdefault("product_map", {})

def add_product_mapping(pattern: str, corrected: str, confidence: float = 1.0) -> None:
    pm = _kb_get_product_map()
    pm[pattern] = {"corrected": corrected, "confidence": confidence}
    save_kb(CORRECTION_KB)


# =============================================================================
# Field & Value correction (local KB + fuzzy fallback)
# =============================================================================

def correct_field(term: str, threshold: int = 85) -> Tuple[str, float, str]:
    norm = " ".join((term or "").split()).strip()
    if not norm:
        return norm, 0.0, "Empty field"

    if norm in CORRECTION_KB.get("fields", {}):
        kb_entry = CORRECTION_KB["fields"][norm]
        return kb_entry["corrected"], 1.0, "Matched from KB (field)"

    best = _extract_one(norm, CANONICAL_FIELDS)
    if best:
        best_choice, score = best
        if score >= threshold:
            return best_choice, score / 100.0, "Fuzzy-matched"
    return norm, 0.0, "No high-confidence match"

def correct_value(field: str, value: str, threshold: int = 85) -> Tuple[str, float, str]:
    norm_val = " ".join(str(value or "").split()).strip()
    if not norm_val:
        return norm_val, 0.0, "Empty value"

    is_product_field = bool(re.search(r"product", (field or ""), flags=re.I))

    if is_product_field:
        pm = _kb_get_product_map()
        for pat, meta in pm.items():
            if re.search(pat, norm_val, flags=re.IGNORECASE):
                return meta["corrected"], float(meta.get("confidence", 1.0)), f"Product autocorrect (KB): {pat}"
        for pat, corrected in PRODUCT_VALUE_MAP.items():
            if re.search(pat, norm_val, flags=re.IGNORECASE):
                return corrected, 1.0, f"Product autocorrect (built-in): {pat}"
        return norm_val, 1.0, "Product: no mapping applied"

    field_kb = CORRECTION_KB.get("values", {}).get(field, {})
    if norm_val in field_kb:
        kb_entry = field_kb[norm_val]
        return kb_entry["corrected"], 1.0, f"Matched from KB (value of {field})"

    candidates = KNOWN_VALUES.get(field, [])
    if candidates:
        best = _extract_one(norm_val, candidates)
        if best and best[1] >= threshold:
            return best[0], best[1] / 100.0, f"Fuzzy-matched value for {field}"

    return norm_val, 0.0, "No high-confidence match"


def update_kb_field(original: str, corrected: str, confidence: float) -> None:
    CORRECTION_KB.setdefault("fields", {})
    CORRECTION_KB["fields"][original] = {"corrected": corrected, "confidence": confidence}
    save_kb(CORRECTION_KB)

def update_kb_value(field: str, original: str, corrected: str, confidence: float) -> None:
    CORRECTION_KB.setdefault("values", {})
    CORRECTION_KB["values"].setdefault(field, {})
    CORRECTION_KB["values"][field][original] = {"corrected": corrected, "confidence": confidence}
    save_kb(CORRECTION_KB)


# =============================================================================
# AutoGen agent reply (kept to support register_reply in some flows)
# =============================================================================

def reply_func(recipient, messages=None, **_) -> Tuple[bool, Dict[str, Any]]:
    msg = (messages or [{}])[-1]
    msg_type = msg.get("type", "field")   # "field" or "value"
    term = msg.get("content", "")
    field = msg.get("field", "")

    if msg_type == "field":
        fixed, conf, note = correct_field(term)
        result = {
            "original": term,
            "corrected": fixed,
            "confidence": round(conf, 2),
            "type": "field",
            "note": note
        }
    else:  # value correction
        fixed, conf, note = correct_value(field, term)
        result = {
            "original": term,
            "corrected": fixed,
            "confidence": round(conf, 2),
            "type": "value",
            "field": field,
            "note": note
        }

    return True, {"name": getattr(recipient, "name", "AutoCorrectionAgent"), "role": "assistant", "content": json.dumps(result)}

def create_autocorrection_agent():
    agent = _make_agent()
    try:
        agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)  # type: ignore[attr-defined]
    except Exception:
        pass
    return agent


# =============================================================================
# Utilities you can call from pipeline/UI
# =============================================================================

def update_kb(item_type: str, original: str, corrected: str, confidence: float, field: Optional[str] = None) -> None:
    if item_type == "field":
        update_kb_field(original, corrected, confidence)
    elif item_type == "value":
        if not field:
            raise ValueError("Field name must be provided when updating a value correction.")
        update_kb_value(field, original, corrected, confidence)
    else:
        raise ValueError(f"Unknown type {item_type}. Must be 'field' or 'value'.")

def normalize_value(field: str, value: str) -> str:
    """Simple normalization for common field types (non-Product)."""
    if not value:
        return value
    fl = (field or "").lower()

    if fl in ["loaddate", "bol date", "billofladingdate"]:
        # Try multiple formats → ISO
        iso, _ = _normalize_date(value)
        if iso:
            return iso

    if fl in ["origin", "destination", "ship to", "consigneenameaddress", "shiptonameaddress", "shippernameaddress"]:
        return re.sub(r"\s+", " ", value).strip().replace(" ,", ",")

    return value


# =============================================================================
# Record-level autocorrect for your extraction payload (NEW)
# =============================================================================

def autocorrect_record(rec: Dict[str, Any], debug: bool = True) -> Dict[str, Any]:
    """
    Mutates a single extraction response to:
      - normalize Product/ProductName (RD99C → Renewable Diesel)
      - normalize BillOfLadingDate → ISO
      - canonicalize HazardClass/MOT
      - parse Gross/Net weights and Temperature
      - strip label noise & salvage IDs
      - canonicalize addresses
      - attach raw→canonical debug mappings
      - append autocorrect_results entries
    """
    x = json.loads(json.dumps(rec))  # deep copy-safe

    # Extract values (flattened dictionary of field:value)
    ed = x.get("extraction_results", {})
    notes: List[Dict[str, Any]] = []

    # --- 1. Product normalization ---
    prod_raw = ed.get("Product") or ed.get("ProductName")
    un = ed.get("UNNumber")
    prod_norm, prod_note = _normalize_product(prod_raw, un)
    if prod_norm:
        ed["Product"] = prod_norm
        ed["ProductName"] = prod_norm
        if prod_raw and prod_raw.strip() != prod_norm:
            notes.append({
                "field": "Product",
                "field_value_correction": {
                    "original": prod_raw,
                    "corrected": prod_norm,
                    "confidence": 0.99,
                    "note": prod_note,
                    "type": "value"
                }
            })

    # --- 2. Date normalization ---
    bol_iso, bol_note = _normalize_date(ed.get("BillOfLadingDate"))
    if bol_iso:
        notes.append({
            "field": "BillOfLadingDate",
            "field_value_correction": {
                "original": ed.get("BillOfLadingDate"),
                "corrected": bol_iso,
                "confidence": 0.98,
                "note": bol_note or "",
                "type": "date"
            }
        })
        ed["BillOfLadingDate"] = bol_iso

    # --- 3. Hazard / UN normalization ---
    if ed.get("HazardClass"):
        orig = ed["HazardClass"]
        canon = _normalize_hazard(orig)
        if canon != orig:
            notes.append({
                "field": "HazardClass",
                "field_value_correction": {
                    "original": orig,
                    "corrected": canon,
                    "confidence": 0.95,
                    "note": "canonical hazard class",
                    "type": "value"
                }
            })
        ed["HazardClass"] = canon
    if un:
        ed["UNNumber"] = str(un).upper()

    # --- 4. Mode of Transport ---
    for f in ("ModeOfTransport", "MOT"):
        if ed.get(f):
            ed[f] = _normalize_mot(ed[f])

    # --- 5. Weights ---
    for src, tgt in (("GrossWeight", "GrossWeight"), ("NetWeight", "NetWeight")):
        val, unit = _parse_weight_block(ed.get(src))
        if val is not None:
            ed[tgt] = {"value": val, "unit": unit}

    # --- 6. Temperature ---
    t_val, t_unit = _parse_temperature(ed.get("Temperature"))
    if t_val is not None:
        ed["Temperature"] = {"value": t_val, "unit": t_unit}

    # --- 7. Label noise cleanup ---
    for noisy in ("DocumentRefNumber", "Terminal", "BatchNumber", "SealNumber",
                  "DeliveryNote", "InvoiceNumber", "DriverLicense", "VehicleNumber",
                  "Dispatcher", "LoadID", "UnloadingTime", "LoadingTime"):
        v = ed.get(noisy)
        if v is None or isinstance(v, dict):
            continue
        s = str(v).strip()
        if LABEL_NOISE.match(s):
            salv = _extract_first_id(s)
            ed[noisy] = salv
        else:
            ed[noisy] = _canon(s)

    # --- 8. Canonicalize addresses/entities spacing ---
    for addr in ("Origin","Destination","Ship To","ConsigneeNameAddress","ShipperNameAddress","Shipper","Consignee"):
        if ed.get(addr):
            ed[addr] = _canon(ed[addr])

    # --- 9. Debug mappings (if available) ---
    import logging
    debug_mappings = x.get("debug_mappings", {})
    if debug and debug_mappings:
        for field, mapping in debug_mappings.items():
            logging.info(
                "[AutoCorrectionAgent] Mapped raw key/value to canonical field",
                extra={
                    "canonical_field": field,
                    "raw_key": mapping.get("raw_key"),
                    "raw_value": mapping.get("raw_value"),
                    "corrected_value": ed.get(field, "")
                },
            )

    # --- 10. Append notes to autocorrect_results ---
    x["extraction_results"] = ed
    x["autocorrect_results"] = (rec.get("autocorrect_results") or []) + notes

    # --- 11. Annotate validation results ---
    if "validation_results" in x:
        vr = x["validation_results"] or {}
        vr.setdefault("notes", [])
        if bol_iso:
            vr["notes"].append(f"BillOfLadingDate normalized to {bol_iso}")
        if prod_norm and prod_raw and prod_raw.strip() != prod_norm:
            vr["notes"].append(f"Product/ProductName normalized to '{prod_norm}'")
        x["validation_results"] = vr

    return x


# =============================================================================
# Pipeline helpers (existing dict/list support) + nested record support (NEW)
# =============================================================================

def apply_autocorrections(struct: Any, fields: Optional[List[str]] = None, chroma_threshold: float = 0.25) -> Any:
    """
    Apply Chroma-based autocorrect first, then local KB fallback.
    Supports:
      - dict map: { Field: Value }
      - list of rows: [{ "Field": ..., "Value": ... }, ...]
      - full extraction record with 'extraction_results.extracted_data' (NEW)
    """
    # NEW: full extraction record
    if isinstance(struct, dict) and "extraction_results" in struct and "extracted_data" in struct.get("extraction_results", {}):
        # First, run deterministic record-level normalization
        struct = autocorrect_record(struct)

        # Then, pass over values via Chroma/KB (non-destructive)
        ed = struct["extraction_results"]["extracted_data"]
        keys = fields or list(ed.keys())
        for f in keys:
            if not isinstance(f, str) or not f.strip():
                continue
            v = ed.get(f, "")
            if isinstance(v, dict):  # skip parsed objects like weights/temperature
                continue
            v = str(v or "")
            v2, _ = autocorrect(f, v, threshold=chroma_threshold)
            fixed, _, _ = correct_value(f, v2)
            if fixed != v and fixed != "":
                ed[f] = fixed
                struct.setdefault("autocorrect_results", []).append({
                    "term": f,
                    "correction": {"original": v, "corrected": fixed, "confidence": 0.9, "type": "value", "note": "kb/chroma"}
                })
        return struct

    # dict form
    if isinstance(struct, dict):
        keys = fields or list(struct.keys())
        for f in keys:
            if not isinstance(f, str) or not f.strip():
                continue
            v = str(struct.get(f, "") or "")
            v2, _ = autocorrect(f, v, threshold=chroma_threshold)
            fixed, _, _ = correct_value(f, v2)
            struct[f] = fixed
        return struct

    # list-of-rows form
    if isinstance(struct, list):
        for row in struct:
            if not isinstance(row, dict):
                continue
            f = row.get("Field")
            if not isinstance(f, str) or not f.strip():
                continue
            v = str(row.get("Value", "") or "")
            v2, _ = autocorrect(f, v, threshold=chroma_threshold)
            fixed, _, _ = correct_value(f, v2)
            row["Value"] = fixed
            if "ValidationStatus" in row:
                row["ValidationStatus"] = "Valid" if fixed and fixed != "N/A" else "Invalid"
        return struct

    return struct
