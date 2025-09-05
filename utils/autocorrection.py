import re
from datetime import datetime

# --- Product Mappings ---
PRODUCT_MAPPING = {
    "RD99": "Renewable Diesel",
    "RD99C": "Renewable Diesel",       # 👈 add exact code mapping
    "RD100": "Renewable Diesel 100",
    "ULSD": "Ultra Low Sulfur Diesel",
    "JET A": "Jet Fuel A",
}

HEADER_TOKENS = {"hazmat", "id", "product", "shipped", "qty", "volume", "net", "wt", "gross", "weight"}

def _looks_like_table_header(s: str) -> bool:
    tokens = re.findall(r"[A-Za-z]+", (s or "").lower())
    return sum(t in HEADER_TOKENS for t in tokens) >= 4

def _has_alphanumeric_code(s: str) -> bool:
    return bool(re.search(r"[A-Za-z]+\d+[A-Za-z]*", s or ""))


# --- Core product autocorrection ---
def autocorrect_product(product_str: str, *, field_name: str = "") -> str:
    if not product_str:
        return ""
    s = str(product_str).strip()

    # Skip typical table headers
    if _looks_like_table_header(s):
        return s

    # Fix obvious typos
    s = re.sub(r"\bdise+el\b", "diesel", s, flags=re.I)

    # If it looks like a code, preserve code but map to readable name if known
    if _has_alphanumeric_code(s):
        code = s.upper()
        if code in PRODUCT_MAPPING:
            return PRODUCT_MAPPING[code]  # RD99C → Renewable Diesel
        return code

    # Otherwise, map long-form names if found
    upper = s.upper()
    if upper in PRODUCT_MAPPING:
        return PRODUCT_MAPPING[upper]

    return s


# --- Unified field autocorrect ---
def autocorrect_field(field_name: str, value: str) -> str:
    if not value:
        return ""
    fname = (field_name or "").strip().lower()

    if "product" in fname:   # Product, ProductName, ProductDetails
        return autocorrect_product(value, field_name=fname)

    # Example: normalize dates
    if "date" in fname:
        for fmt in ("%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
            except Exception:
                continue

    return str(value).strip()


# --- Backwards compatibility for validation/extraction ---
def correct_value(field: str, value: str, threshold: int = 85):
    """
    Backwards-compatible wrapper for extraction_agent.
    Applies field-aware autocorrections.
    Returns (corrected_value, confidence, reason).
    """
    if not value:
        return "", 0.0, "Empty value"

    fixed = autocorrect_field(field, value)
    if fixed != value:
        return fixed, 1.0, f"AutoCorrected for {field}"
    return value, 1.0, "No correction"
