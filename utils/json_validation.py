# utils/json_validation.py
from __future__ import annotations
from typing import Dict, Any, Tuple, List, Optional
import re
from datetime import datetime

Number = float

# -----------------------------
# Normalizers (lightweight, no 3rd-party deps)
# -----------------------------
def _to_str(x: Any) -> str:
    if x is None:
        return ""
    return str(x).strip()

def _try_parse_number(s: str) -> Optional[Number]:
    if not s:
        return None
    # keep digits, dot, minus, and comma as thousands sep
    t = re.sub(r"[^0-9\-,\.]", "", s)
    # if both comma and dot exist, assume comma is thousands
    if "," in t and "." in t:
        t = t.replace(",", "")
    else:
        # if only comma, treat it as decimal point
        if "," in t and "." not in t:
            t = t.replace(",", ".")
    try:
        return float(t)
    except:
        return None

def _try_parse_date(s: str) -> Optional[str]:
    """Return ISO date (YYYY-MM-DD) when possible; otherwise None."""
    if not s:
        return None
    s2 = s.strip()
    # Common formats
    fmts = [
        "%m/%d/%Y", "%m/%d/%y",
        "%Y-%m-%d", "%Y/%m/%d",
        "%d-%m-%Y", "%d/%m/%Y",
        "%b %d, %Y", "%B %d, %Y",         # Jun 07, 2025 ; June 07, 2025
        "%m-%d-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S",
        "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f"
    ]
    for f in fmts:
        try:
            dt = datetime.strptime(s2, f)
            return dt.strftime("%Y-%m-%d")
        except:
            continue
    # Try to extract a date-like token
    m = re.search(r"(\d{4})[-/](\d{2})[-/](\d{2})", s2)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None

def _normalize_units(s: str) -> str:
    """Very small unit normalizer for common tokens; extend as needed."""
    if not s:
        return ""
    out = s
    # common LB/lbs
    out = re.sub(r"\b(lbs?|LBs?)\b", "lbs", out, flags=re.IGNORECASE)
    out = re.sub(r"\bkg\b", "kg", out, flags=re.IGNORECASE)
    out = re.sub(r"\bUSG\b", "USG", out, flags=re.IGNORECASE)
    out = re.sub(r"\bUG6\b", "UG6", out, flags=re.IGNORECASE)
    out = re.sub(r"\bUGL\b", "UGL", out, flags=re.IGNORECASE)
    out = re.sub(r"\b°F\b", "°F", out)
    out = re.sub(r"\b°C\b", "°C", out)
    return out

def _normalize_value_for_compare(s: str) -> str:
    # unify whitespace and common units
    s = " ".join(s.split())
    s = _normalize_units(s)
    return s

# -----------------------------
# Comparison + Auto-correction
# -----------------------------
def _close_numbers(a: Optional[Number], b: Optional[Number], rel_tol: float = 0.005, abs_tol: float = 0.0) -> bool:
    """Relative tolerance default 0.5%."""
    if a is None or b is None:
        return False
    if a == b:
        return True
    diff = abs(a - b)
    if a != 0:
        return (diff / abs(a)) <= rel_tol or diff <= abs_tol
    return diff <= abs_tol

def _similar_string(a: str, b: str) -> bool:
    """Simple token-overlap similarity ≥ 0.8 => accept as same."""
    if not a and not b:
        return True
    if not a or not b:
        return False
    ta = set(re.findall(r"[a-zA-Z0-9\.\-]+", a.lower()))
    tb = set(re.findall(r"[a-zA-Z0-9\.\-]+", b.lower()))
    if not ta and not tb:
        return True
    inter = len(ta & tb)
    uni = len(ta | tb)
    return (inter / max(1, uni)) >= 0.8

def validate_and_autocorrect_against_expected(
    filename: str,
    extracted_completed: Dict[str, Any],   # extraction ∪ expected (extraction precedence)
    expected_for_file: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Validate completed extraction against expected JSON frame and auto-correct:
      - If extracted missing/blank -> replace with expected (if available)
      - If numeric is close to expected -> keep extracted
      - If numeric obviously wrong but expected is present -> use expected
      - If date formats differ -> normalize to ISO (YYYY-MM-DD) when possible
      - Otherwise, if strings highly similar -> keep extracted
      - Else -> prefer extracted if non-empty; fallback to expected; else '(blank)'

    Returns:
      (final_map, report)
      report = {
        "ok": bool,
        "file": filename,
        "issues": [ { field, extracted, expected, action, reason } ... ]
      }
    """
    issues: List[Dict[str, Any]] = []
    final_map: Dict[str, Any] = {}
    keys = set(extracted_completed.keys()) | set(expected_for_file.keys())

    for k in sorted(keys):
        raw = _to_str(extracted_completed.get(k, ""))
        exp = _to_str(expected_for_file.get(k, ""))

        raw_norm = _normalize_value_for_compare(raw)
        exp_norm = _normalize_value_for_compare(exp)

        # numeric?
        raw_num = _try_parse_number(raw_norm)
        exp_num = _try_parse_number(exp_norm)
        # date?
        raw_date = _try_parse_date(raw_norm)
        exp_date = _try_parse_date(exp_norm)

        action = "kept_extraction"
        reason = "default"

        if raw == "" and exp != "":
            final_map[k] = exp
            action = "used_expected_missing_extraction"
            reason = "extraction_blank"
        elif raw_num is not None or exp_num is not None:
            # numeric logic
            if raw_num is None and exp_num is not None:
                final_map[k] = exp
                action = "used_expected_numeric"
                reason = "extraction_not_numeric"
            elif exp_num is None and raw_num is not None:
                final_map[k] = raw
                action = "kept_extraction_numeric"
                reason = "expected_not_numeric"
            else:
                # both numeric -> check closeness
                if _close_numbers(raw_num, exp_num, rel_tol=0.005, abs_tol=0.0):
                    final_map[k] = raw  # accept extracted formatting/units
                    action = "kept_extraction_numeric_close"
                    reason = "within_tolerance"
                else:
                    # far apart -> prefer extraction if non-empty, else expected
                    # You can invert if you want expected to dominate when far apart.
                    final_map[k] = raw if raw != "" else exp
                    action = "kept_extraction_numeric_far" if raw != "" else "used_expected_numeric_far"
                    reason = "beyond_tolerance"
        elif raw_date or exp_date:
            # date logic -> use normalized ISO if parseable
            chosen = raw_date or exp_date
            final_map[k] = chosen
            if raw_date and not exp_date:
                action, reason = "normalized_extraction_date", "date_normalized"
            elif exp_date and not raw_date:
                action, reason = "used_expected_date", "extraction_unparseable_date"
            else:
                # both parseable -> keep extraction ISO
                action, reason = "normalized_extraction_date", "both_dates_parseable"
        else:
            # string logic
            if raw and exp and _similar_string(raw_norm, exp_norm):
                final_map[k] = raw
                action, reason = "kept_extraction_text_similar", "high_similarity"
            elif raw != "":
                final_map[k] = raw
                action, reason = "kept_extraction_text", "non_empty_extraction"
            elif exp != "":
                final_map[k] = exp
                action, reason = "used_expected_text", "extraction_blank"
            else:
                final_map[k] = "(blank)"
                action, reason = "blank", "both_blank"

        if action not in ("kept_extraction_numeric_close", "kept_extraction_text_similar", "normalized_extraction_date", "kept_extraction_text"):
            issues.append({
                "field": k,
                "extracted": raw or None,
                "expected": exp or None,
                "action": action,
                "reason": reason
            })

    ok = len(issues) == 0
    report = {"ok": ok, "file": filename, "issues": issues}
    return final_map, report
