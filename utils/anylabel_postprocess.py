
import re
from typing import Dict, Tuple, List

PAGE_SUFFIX_RE = re.compile(r"__(page\d+)$", re.IGNORECASE)

LABEL_HINTS = [
    # Common BOL/rail labels that appear in your samples; used to truncate spillover values
    "BOL Number", "BOL No", "Shippers BOL No", "Shipment No", "Car No", "Rail Car No", "Railcar Number",
    "Bill Type", "Ship Date", "Load Date", "Weigh Timestamp", "BOL Date and Time", "Est. Arrival Date",
    "Carrier", "Route", "Shipping Terms", "EPA ID", "EPA COMPANY ID", "Hazard Class", "UN", "STCC", "STCC Code",
    "Net Weight", "Gross Weight", "Net Gallons", "Net Barrels", "Seals", "Seal Numbers", "Seal Number", "Stage/Truck/Container/Rail/Seal",
    "Product", "FUEL D-CODE", "BUY/SELL REASON CODE", "Canada CFR", "Batch #", "Printed", "Phone", "Emergency", "EMERGENCY CONTACT",
    "Consignee", "Shipper", "Sold To", "Freight Billing To", "Shipping From", "Shipping To", "In Care Of", "Notify Party",
    "Importer", "Exporter", "CAS Number", "Harmonized", "ERAP", "ERAP Phone", "Placarded", "Placards", "Special Commodity Ind",
]

def _label_regex_tokens(labels: List[str]) -> str:
    esc = [re.escape(l) for l in labels]
    return r"(?:%s)\b" % ("|".join(sorted(esc, key=len, reverse=True)))

def merge_page_suffixes(raw: Dict[str, str]) -> Dict[str, str]:
    merged = {}
    buckets = {}
    for k, v in raw.items():
        m = PAGE_SUFFIX_RE.search(k)
        if m:
            root = k[: m.start()]
            buckets.setdefault(root, []).append(v)
        else:
            merged[k] = v
    for root, vals in buckets.items():
        # Prefer the first non-empty, else join non-duplicates
        cleaned = [x.strip() for x in vals if x and x.strip()]
        if root in merged and merged[root].strip():
            # Already has a value: extend if others add new info
            base = merged[root].strip()
            for c in cleaned:
                if c not in base:
                    base += " " + c
            merged[root] = base
        else:
            merged[root] = cleaned[0] if cleaned else ""
    return merged

def truncate_spillover(raw: Dict[str, str], label_hints: List[str]=None) -> Dict[str, str]:
    if label_hints is None:
        label_hints = LABEL_HINTS
    # Build a regex that detects any label hints appearing inside values
    token = _label_regex_tokens(label_hints)
    hint_re = re.compile(token, flags=re.IGNORECASE)
    out = {}
    for k, v in raw.items():
        if not isinstance(v, str):
            out[k] = v
            continue
        # Stop value at the next label hint, if present
        m = hint_re.search(v)
        if m:
            out[k] = v[: m.start()].strip(" :;,-\n\t")
        else:
            out[k] = v.strip()
    return out

def normalize_whitespace(raw: Dict[str, str]) -> Dict[str, str]:
    ws_re = re.compile(r"[ \t\x0b\r\f]+")  # collapse spaces/tabs
    nl_re = re.compile(r"\n{2,}")            # collapse many newlines
    out = {}
    for k, v in raw.items():
        if isinstance(v, str):
            v2 = v.replace("\u00a0", " ")
            v2 = nl_re.sub("\n", v2)
            v2 = ws_re.sub(" ", v2)
            out[k] = v2.strip()
        else:
            out[k] = v
    return out

def postprocess_anylabel(raw: Dict[str, str]) -> Dict[str, str]:
    # 1) merge page-suffixed keys  2) trim spillover at next label  3) normalize whitespace
    step1 = merge_page_suffixes(raw)
    step2 = truncate_spillover(step1)
    step3 = normalize_whitespace(step2)
    return step3
