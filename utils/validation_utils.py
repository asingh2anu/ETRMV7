# ---- validation_utils.py ----
import re
import os
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple

# Optional fuzzy similarity
try:
    from rapidfuzz.fuzz import ratio as fuzz_ratio  # fast & good
except Exception:
    fuzz_ratio = None

try:
    import pandas as pd
except Exception:
    pd = None

# ------------------ Normalization & Similarity ------------------
PUNCT_RE = re.compile(r"[^\w\s]")
SPACE_RE = re.compile(r"\s+")

def _norm(s: Optional[str]) -> str:
    if s is None:
        return ""
    s = str(s).strip()
    s = PUNCT_RE.sub(" ", s)
    s = SPACE_RE.sub(" ", s)
    return s.casefold()

def _simple_ratio(a: str, b: str) -> int:
    # Fallback similarity (0..100)
    if not a and not b:
        return 100
    if not a or not b:
        return 0
    ta, tb = set(a.split()), set(b.split())
    if not ta and not tb:
        return 100
    if not ta or not tb:
        return 0
    inter = len(ta & tb)
    union = len(ta | tb)
    return int(round(100 * inter / union)) if union else 0

def _similarity(a: str, b: str) -> int:
    A, B = _norm(a), _norm(b)
    if fuzz_ratio:
        return int(fuzz_ratio(A, B))
    return _simple_ratio(A, B)

def _parse_date_any(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    s = str(s).strip()
    fmts = [
        "%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y",
        "%d/%m/%Y", "%m/%d/%Y",
        "%Y/%m/%d", "%d.%m.%Y", "%Y.%m.%d"
    ]
    for f in fmts:
        try:
            return datetime.strptime(s, f)
        except Exception:
            pass
    digits = re.findall(r"\d+", s)
    try:
        if len(digits) == 3:
            a, b, c = digits
            if len(a) == 4:
                return datetime(int(a), int(b), int(c))
            if len(c) == 4:
                for (d1, d2) in [(int(a), int(b)), (int(b), int(a))]:
                    try:
                        return datetime(int(c), d1, d2)
                    except Exception:
                        continue
    except Exception:
        pass
    return None

# ------------------ Excel Mapping ------------------
FIELD_TO_ACTUAL_COL = {
    "Product": "Actual Product",
    "ProductName": "Actual Product",  # allow either
    "Origin": "Actual Origin",
    "Destination": "Actual Destination",
    "Shipper": "Actual Shipper",
    "ShipperNameAddress": "Actual Shipper",  # looser compare
    "ShippersBOLNo": "Actual BOL number",
    "BillOfLadingDate": "Actual BOL Date",
    "MOT": "Actual MOT",
    "ModeOfTransport": "Actual MOT",
    "Ship To": "Actual Ship to",
}

DATE_FIELDS = {"BillOfLadingDate"}
ADDRESS_LIKE = {"Origin", "Destination", "Ship To", "ShipperNameAddress"}

DEFAULT_THRESHOLDS = {
    "exact": 100,
    "address": 70,   # addresses often differ in formatting
    "generic": 80,   # names, products, MOT
}

# ------------------ NEW: Rule-based validation helpers ------------------
MOT_ENUM = {
    "road", "truck", "rail", "rail car", "railcar",
    "vessel", "sea", "barge", "air"
}

COUNTRY_TOKENS = {
    "usa", "canada", "india", "mexico", "uk", "united states", "united kingdom",
    "germany", "france", "italy", "spain", "china", "japan", "australia"
}

WEIGHT_UNIT_RE = re.compile(r"\b(\d+(?:[.,]\d+)*)\s*(kg|kilograms?|lb|pounds?|mt|tons?)\b", re.I)
TEMP_RE = re.compile(r"\b(-?\d+(?:\.\d+)?)\s*([CF])\b", re.I)
UN_RE = re.compile(r"^UN\s?\d{4}$", re.I)
HAZARD_RE = re.compile(r"^(class\s*\d(?:\.\d)?)$|^\d(?:\.\d)?$", re.I)
ALNUM_ID_RE = re.compile(r"^[A-Za-z0-9\-/_.]+$")

def _to_float(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", ""))
    except Exception:
        return None

def _first_weight(text: str) -> Optional[Tuple[float, str]]:
    m = WEIGHT_UNIT_RE.search(text or "")
    if not m:
        return None
    val = _to_float(m.group(1))
    unit = m.group(2).lower()
    return (val, unit) if val is not None else None

def _first_temp(text: str) -> Optional[Tuple[float, str]]:
    m = TEMP_RE.search(text or "")
    if not m:
        return None
    try:
        return (float(m.group(1)), m.group(2).upper())
    except Exception:
        return None

def _is_mot(value: str) -> bool:
    v = _norm(value)
    return any(v == t or t in v for t in MOT_ENUM)

def _has_country_token(addr: str) -> bool:
    a = _norm(addr)
    return any(tok in a for tok in COUNTRY_TOKENS)

def _digits(s: str) -> str:
    return "".join(ch for ch in str(s) if ch.isdigit())

def _add_match(matches: List[Dict[str, Any]], field: str, extracted: Any, actual: Any, passed: bool, sim: int = 100, strategy: str = "rule") -> None:
    matches.append({
        "field": field,
        "extracted": extracted,
        "actual": actual,
        "similarity": sim,
        "pass": bool(passed),
        "strategy": strategy
    })

def _add_issue(issues: List[Dict[str, Any]], field: str, extracted: Any, actual: Any, reason: str, sim: int = 0) -> None:
    issues.append({
        "field": field,
        "extracted": extracted,
        "actual": actual,
        "similarity": sim,
        "reason": reason
    })

def validate_with_rules(extracted: Dict[str, Any], filename: str) -> Dict[str, Any]:
    """
    Rule-based & cross-field validation used when Excel ground truth is missing
    or to augment Excel-based checks. Returns {ok, matches, issues}.
    """
    matches: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    ok_all = True

    # BOL number: basic length + filename containment
    bol = str(extracted.get("ShippersBOLNo") or "").strip()
    if bol:
        digits = _digits(bol)
        basic_ok = (5 <= len(digits) <= 16)
        _add_match(matches, "ShippersBOLNo", bol, None, basic_ok, strategy="rule_id_length")
        if not basic_ok:
            ok_all = False
            _add_issue(issues, "ShippersBOLNo", bol, None, "id_length_out_of_range")

        fn_digits = _digits(filename)
        in_name = bool(digits and digits in fn_digits)
        _add_match(matches, "ShippersBOLNo", bol, filename, in_name, strategy="rule_filename_contains_id")
        if not in_name:
            ok_all = False
            _add_issue(issues, "ShippersBOLNo", bol, filename, "filename_missing_id_fragment")
    else:
        ok_all = False
        _add_issue(issues, "ShippersBOLNo", None, None, "missing_extraction")

    # Dates plausible
    for dfld in ("BillOfLadingDate", "LoadDate"):
        dval = extracted.get(dfld)
        if dval:
            d = _parse_date_any(dval)
            plausible = False
            if d:
                plausible = (1990 <= d.year <= 2100)
            _add_match(matches, dfld, dval, None, bool(plausible), strategy="rule_date_plausible")
            if not plausible:
                ok_all = False
                _add_issue(issues, dfld, dval, None, "date_unparseable_or_implausible")
        else:
            _add_match(matches, dfld, None, None, False, strategy="rule_date_missing")

    # UN number / Hazard class patterns
    un = str(extracted.get("UNNumber") or "").strip()
    if un:
        ok_un = bool(UN_RE.match(un))
        _add_match(matches, "UNNumber", un, "UN1234", ok_un, strategy="rule_pattern")
        if not ok_un:
            ok_all = False
            _add_issue(issues, "UNNumber", un, "UN1234", "pattern_mismatch")

    hz = str(extracted.get("HazardClass") or "").strip()
    if hz:
        ok_hz = bool(HAZARD_RE.match(hz))
        _add_match(matches, "HazardClass", hz, "Class3", ok_hz, strategy="rule_pattern")
        if not ok_hz:
            ok_all = False
            _add_issue(issues, "HazardClass", hz, "Class3", "pattern_mismatch")

    # MOT enum
    mot = (extracted.get("MOT") or extracted.get("ModeOfTransport") or "")
    if mot:
        ok_mot = _is_mot(mot)
        _add_match(matches, "MOT/ModeOfTransport", mot, "one of MOT_ENUM", ok_mot, strategy="rule_enum")
        if not ok_mot:
            ok_all = False
            _add_issue(issues, "MOT/ModeOfTransport", mot, list(MOT_ENUM), "not_in_enum")

    # Quantity positive integer
    qty = extracted.get("Quantity")
    if qty is not None:
        try:
            q = int(str(qty).strip())
            ok_qty = q > 0
        except Exception:
            ok_qty = False
        _add_match(matches, "Quantity", qty, ">0", ok_qty, strategy="rule_range")
        if not ok_qty:
            ok_all = False
            _add_issue(issues, "Quantity", qty, ">0", "invalid_or_nonpositive")

    # Weights parse + Gross >= Net
    gw = extracted.get("GrossWeight") or ""
    nw = extracted.get("NetWeight") or ""
    gw_parsed = _first_weight(str(gw))
    nw_parsed = _first_weight(str(nw))
    if gw:
        _add_match(matches, "GrossWeight_parse", gw, "number+unit", bool(gw_parsed), strategy="rule_parse")
        if not gw_parsed:
            _add_issue(issues, "GrossWeight", gw, "number+unit", "parse_failed")
            ok_all = False
    if nw:
        _add_match(matches, "NetWeight_parse", nw, "number+unit", bool(nw_parsed), strategy="rule_parse")
        if not nw_parsed:
            _add_issue(issues, "NetWeight", nw, "number+unit", "parse_failed")
            ok_all = False
    if gw_parsed and nw_parsed:
        gval, gutter = gw_parsed
        nval, nutter = nw_parsed
        if gutter == nutter:
            ok_g_ge_n = gval >= nval
            _add_match(matches, "Gross>=Net", f"{gval} {gutter}", f"{nval} {nutter}", ok_g_ge_n, strategy="rule_cross_field")
            if not ok_g_ge_n:
                ok_all = False
                _add_issue(issues, "Gross>=Net", f"{gval} {gutter}", f"{nval} {nutter}", "gross_less_than_net")

    # Temperature plausible
    temp = str(extracted.get("Temperature") or "")
    t = _first_temp(temp)
    if temp:
        plausible_t = False
        if t:
            val, unit = t
            if unit == "F":
                plausible_t = (-50 <= val <= 200)
            elif unit == "C":
                plausible_t = (-45 <= val <= 93)
        _add_match(matches, "Temperature", temp, "plausible range", bool(plausible_t), strategy="rule_range")
        if not plausible_t:
            ok_all = False
            _add_issue(issues, "Temperature", temp, "plausible range", "out_of_range_or_parse_failed")

    # Address-like heuristics
    for addr_field in ("Origin", "Destination", "Ship To", "ConsigneeNameAddress", "ShipperNameAddress"):
        val = extracted.get(addr_field)
        if val:
            has_digit = any(ch.isdigit() for ch in str(val))
            has_country = _has_country_token(str(val))
            ok_addr = has_digit or has_country
            _add_match(matches, addr_field, val, "address-like", ok_addr, strategy="rule_address_heuristic")
            if not ok_addr:
                ok_all = False
                _add_issue(issues, addr_field, val, "address-like", "weak_address_signal")

    # Cross-field similarities
    prod = extracted.get("Product")
    pname = extracted.get("ProductName")
    if prod and pname:
        sim = _similarity(str(prod), str(pname))
        passed = sim >= 90
        _add_match(matches, "Product_vs_ProductName", prod, pname, passed, sim=sim, strategy="rule_cross_field")
        if not passed:
            ok_all = False
            _add_issue(issues, "Product_vs_ProductName", prod, pname, "mismatch", sim=sim)

    mot2 = extracted.get("ModeOfTransport")
    if mot and mot2:
        sim = _similarity(str(mot), str(mot2))
        passed = (sim >= 90) or (_is_mot(mot) and _is_mot(mot2))
        _add_match(matches, "MOT_vs_ModeOfTransport", mot, mot2, passed, sim=sim, strategy="rule_cross_field")
        if not passed:
            ok_all = False
            _add_issue(issues, "MOT_vs_ModeOfTransport", mot, mot2, "mismatch", sim=sim)

    shipper = extracted.get("Shipper")
    ship_addr = extracted.get("ShipperNameAddress")
    if shipper and ship_addr:
        sim = _similarity(str(shipper), str(ship_addr))
        passed = sim >= 60
        _add_match(matches, "Shipper_in_ShipperNameAddress", shipper, ship_addr, passed, sim=sim, strategy="rule_cross_field")
        if not passed:
            ok_all = False
            _add_issue(issues, "Shipper_in_ShipperNameAddress", shipper, ship_addr, "weak_inclusion", sim=sim)

    consig = extracted.get("ConsigneeNameAddress")
    shipto = extracted.get("Ship To")
    if consig and shipto:
        sim = _similarity(str(consig), str(shipto))
        passed = sim >= 70
        _add_match(matches, "Consignee_vs_ShipTo", consig, shipto, passed, sim=sim, strategy="rule_cross_field")
        if not passed:
            ok_all = False
            _add_issue(issues, "Consignee_vs_ShipTo", consig, shipto, "mismatch", sim=sim)

    # Basic ID-ish fields not N/A and roughly alnum
    for f in ("DriverLicense", "VehicleNumber", "BatchNumber", "DocumentRefNumber", "SealNumber", "DeliveryNote", "InvoiceNumber", "LoadID"):
        v = str(extracted.get(f) or "").strip()
        if v:
            ok_id = (v.upper() not in {"NA", "N/A", "NONE"}) and bool(ALNUM_ID_RE.search(v))
            _add_match(matches, f, v, "alnum-ish", ok_id, strategy="rule_pattern_loose")
            if not ok_id:
                ok_all = False
                _add_issue(issues, f, v, "alnum-ish", "looks_invalid")

    return {"ok": ok_all, "matches": matches, "issues": issues}

# ------------------ Main validator (Excel + Rules) ------------------
def validate_extraction_against_excel(extracted_data, filename, excel_path, sheet=None):
    thresholds = DEFAULT_THRESHOLDS.copy()
    if pd is None:
        raise ImportError("pandas is required for Excel validation but is not installed.")
    try:
        xls = pd.ExcelFile(excel_path)
        sheet_to_use = sheet if sheet in xls.sheet_names else xls.sheet_names[0]
        df = pd.read_excel(xls, sheet_name=sheet_to_use)
        # ... (rest of your logic here)
    except Exception as e:
        raise RuntimeError(f"Failed to read Excel file: {e}")

    """
    Returns:
      {
        "ok": bool,
        "file": filename,
        "issues": [ {field, extracted, actual, similarity, reason} ],
        "matches": [ {field, extracted, actual, similarity, pass, strategy} ],
        "status": { ready, path, sheet, rows, columns }
      }
    """
    status = {"ready": False, "path": excel_path, "sheet": sheet, "rows": 0, "columns": []}
    result_matches: List[Dict[str, Any]] = []
    result_issues: List[Dict[str, Any]] = []

    ok_all_excel = True
    excel_ready = False
    row = None
    df = None

    # Try to load Excel (non-fatal if missing)
    if pd is not None and os.path.isfile(excel_path):
        try:
            df = pd.read_excel(excel_path, sheet_name=sheet) if sheet else pd.read_excel(excel_path)
            status["rows"] = int(df.shape[0])
            status["columns"] = list(map(str, df.columns))
            status["ready"] = True
            excel_ready = True
        except Exception as e:
            result_issues.append({"error": f"Failed to read Excel: {e}"})
    else:
        if pd is None:
            result_issues.append({"error": "pandas not available to read Excel."})
        else:
            result_issues.append({"error": f"Excel not found at {excel_path}"})

    # If Excel loaded, try to locate row
    if excel_ready and df is not None and "FileName" in df.columns:
        fn_norm = _norm(filename)
        candidates = df[df["FileName"].astype(str).str.casefold() == filename.casefold()]
        if candidates.empty:
            contains = df[df["FileName"].astype(str).str.casefold().str.contains(fn_norm)]
            if not contains.empty:
                row = contains.iloc[0]
        else:
            row = candidates.iloc[0]

    # If we found a row, run per-field Excel comparisons
    if row is not None:
        for ext_key, actual_col in FIELD_TO_ACTUAL_COL.items():
            if ext_key not in extracted_data:
                issue = {
                    "field": ext_key,
                    "extracted": None,
                    "actual": row.get(actual_col, None),
                    "similarity": 0,
                    "reason": "missing_extraction"
                }
                result_issues.append(issue)
                ok_all_excel = False
                continue

            extracted_val = extracted_data.get(ext_key)
            actual_val = row.get(actual_col, "")

            if ext_key in DATE_FIELDS:
                d_ext = _parse_date_any(extracted_val)
                d_act = _parse_date_any(actual_val)
                passed = (d_ext is not None and d_act is not None and d_ext.date() == d_act.date())
                sim = 100 if passed else 0
                result_matches.append({
                    "field": ext_key,
                    "extracted": extracted_val,
                    "actual": actual_val,
                    "similarity": sim,
                    "pass": passed,
                    "strategy": "date_equal"
                })
                if not passed:
                    ok_all_excel = False
                    result_issues.append({
                        "field": ext_key,
                        "extracted": extracted_val,
                        "actual": actual_val,
                        "similarity": sim,
                        "reason": "date_mismatch"
                    })
                continue

            sim = _similarity(str(extracted_val), str(actual_val))
            if ext_key in ADDRESS_LIKE:
                thr = thresholds.get("address", 70)
                strategy = "fuzzy_address"
            else:
                thr = thresholds.get("generic", 80)
                strategy = "fuzzy_generic"

            passed = sim >= thr

            if ext_key in {"ShippersBOLNo"}:
                strategy = "exact_id" if sim == 100 else "id_similarity"
                passed = (sim == 100)

            result_matches.append({
                "field": ext_key,
                "extracted": extracted_val,
                "actual": actual_val,
                "similarity": sim,
                "pass": passed,
                "strategy": strategy
            })
            if not passed:
                ok_all_excel = False
                result_issues.append({
                    "field": ext_key,
                    "extracted": extracted_val,
                    "actual": actual_val,
                    "similarity": sim,
                    "reason": "similarity_below_threshold"
                })
    else:
        # No row found — note it but continue with rules
        result_issues.append({"error": f"No matching FileName row for '{filename}'"})

    # Always augment with rule-based validation (covers fields missing from Excel and adds consistency checks)
    rule_out = validate_with_rules(extracted_data, filename)
    result_matches.extend(rule_out["matches"])
    result_issues.extend(rule_out["issues"])

    ok_all = (ok_all_excel if row is not None else True) and rule_out["ok"]

    return {
        "ok": ok_all,
        "file": filename,
        "issues": result_issues,
        "matches": result_matches,
        "status": status
    }
