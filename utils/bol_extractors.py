import re
from typing import Dict

# ---------- Regex Anchors ----------
PO_RX = re.compile(r"\bPO Number:\s*([^\n]+)", re.I)
ORDER_RX = re.compile(r"\bOrder Number:\s*([^\n]+)", re.I)
BOL_RX = re.compile(r"\bBOL Number:\s*([^\n]+)", re.I)
SHIPMENT_NO_RX = re.compile(r"\bShipment No\.\s*:\s*([^\n]+)", re.I)
ARRIVAL_RX = re.compile(r"\bEst\. Arrival Date:\s*([0-9/\-]+)", re.I)
SHIPMENT_DATE_RX = re.compile(r"\bShipment Date\s*:\s*([0-9/\-]+)", re.I)
CARRIER_RX = re.compile(r"\bCarrier:\s*([^\n]+)", re.I)
SHIP_TERMS_RX = re.compile(r"\bShipping Terms\s*:\s*([^\n]+)", re.I)
ROUTE_RX = re.compile(r"\bRoute:\s*([^\n]+)", re.I)
DELIVERY_RX = re.compile(r"\bDelivery Number\s*:? ?([A-Z0-9\-]+)", re.I)

# ---------- Table Row Regex ----------
ROW_RX = re.compile(
    r"(?m)^X\s+([A-Z0-9]+)\s+([\d,\.]+)\s*UG6\s+([\d,\.]+)\s*UG6\s+([\d,\.]+)\s*LB\s+([\d,\.]+)\s*LB"
)
QTY_BLOCK_RX = re.compile(
    r"Quantity\s*:\s*([\d,\.]+)\s*([A-Z]+).*?"
    r"Volume\s*:\s*([\d,\.]+)\s*([A-Z]+).*?"
    r"Net Weight\s*:\s*([\d,\.]+)\s*(LB|KG).*?"
    r"Gross Weight\s*:\s*([\d,\.]+)\s*(LB|KG)",
    re.I | re.S
)

PRODUCT_CODE_RX = re.compile(r"Product Code\s*:\s*([0-9A-Z]+)", re.I)
ERG_RX = re.compile(r"ERG\s*:\s*([0-9]+)", re.I)
COMPARTMENT_RX = re.compile(r"Compartment Number\s*:\s*([0-9]+)", re.I)
FREIGHT_CLASS_RX = re.compile(r"Freight Class\s*:\s*([0-9]+)", re.I)

# ---------- Address Block (Four Column) ----------
FOURCOL_RX = re.compile(
    r"""(?isx)
    Shipping\s+To:\s*(?P<to>.*?)
    Shipping\s+From:\s*(?P<from>.*?)
    Sold\s+To:\s*(?P<sold>.*?)
    Freight\s+Billing\s+To:\s*(?P<bill>.*?)
    (?=(?:\n\s*\n)|(?:Delivery\s+Number)|(?:Hazmat\s+ID)|(?:BOL\s+Notes)|(?:Stage Truck)|(?:Printed:)|$)
    """
)

# ---------- Hazmat Regex ----------
HAZMAT_RX = re.compile(r"Hazmat Info\s*:\s*([^\n]+)", re.I)

# ---------- Helpers ----------
def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())

def _to_dd_mm_yyyy(date_str: str) -> str:
    """Normalize mm/dd/yyyy or mm-dd-yyyy → dd-mm-yyyy."""
    m = re.match(r"(\d{2})[/-](\d{2})[/-](\d{4})", date_str)
    if not m:
        return date_str
    mm, dd, yyyy = m.groups()
    return f"{dd}-{mm}-{yyyy}"

def _normalize_weight(val: str) -> str:
    m = re.match(r"([\d,\.]+)\s*(LB|KG)", val, re.I)
    if m:
        num, unit = m.groups()
        return f"{num.replace(',', '')} {unit.upper()}"
    return val

def _normalize_volume(val: str) -> str:
    m = re.match(r"([\d,\.]+)\s*([A-Z]+)", val, re.I)
    if m:
        num, unit = m.groups()
        return f"{num} {unit.upper()}"
    return val

# ---------- Extraction Functions ----------
def extract_headline_fields(text: str) -> Dict[str, str]:
    """Extract PO, Order, BOL, Shipment, Dates, Carrier, Shipping Terms, Route, Delivery."""
    out = {}
    m = PO_RX.search(text); out["PO Number"] = _clean(m.group(1)) if m else ""
    m = ORDER_RX.search(text); out["Order Number"] = _clean(m.group(1)) if m else ""
    m = BOL_RX.search(text); out["BOL Number"] = _clean(m.group(1)) if m else ""
    m = SHIPMENT_NO_RX.search(text); out["Shipment No."] = _clean(m.group(1)) if m else ""
    m = ARRIVAL_RX.search(text); out["Est. Arrival Date"] = _to_dd_mm_yyyy(_clean(m.group(1))) if m else ""
    m = SHIPMENT_DATE_RX.search(text); out["Shipment Date"] = _to_dd_mm_yyyy(_clean(m.group(1))) if m else ""
    m = CARRIER_RX.search(text); out["Carrier"] = _clean(m.group(1)) if m else ""
    m = SHIP_TERMS_RX.search(text); out["Shipping Terms"] = _clean(m.group(1)) if m else ""
    m = ROUTE_RX.search(text); out["Route"] = _clean(m.group(1)) if m else ""
    m = DELIVERY_RX.search(text); out["Delivery Number"] = _clean(m.group(1)) if m else ""
    return out

def extract_addresses(text: str) -> Dict[str, str]:
    """Extract Shipping To/From/Sold To/Freight Billing To using 4-column block."""
    out = {"Shipping To": "", "Shipping From": "", "Sold To": "", "Freight Billing To": ""}
    m = FOURCOL_RX.search(text)
    if not m:
        return out
    out["Shipping To"] = _clean(m.group("to"))
    out["Shipping From"] = _clean(m.group("from"))
    out["Sold To"] = _clean(m.group("sold"))
    out["Freight Billing To"] = _clean(m.group("bill"))
    return out

def extract_table_fields(text: str) -> Dict[str, str]:
    """Extract line-item fields like Quantity, Volume, Weights, Product Code, ERG, Compartment, Freight Class."""
    out = {"Product": "", "Quantity": "", "Volume": "", "Net Weight": "", "Gross Weight": "",
           "Product Code": "", "ERG": "", "Compartment Number": "", "Freight Class": ""}

    m = ROW_RX.search(text)
    if m:
        out["Product"] = m.group(1)
        out["Quantity"] = _normalize_volume(m.group(2) + " UG6")
        out["Volume"] = _normalize_volume(m.group(3) + " UG6")
        out["Net Weight"] = _normalize_weight(m.group(4) + " LB")
        out["Gross Weight"] = _normalize_weight(m.group(5) + " LB")

    else:
        # fallback multi-line block
        m2 = QTY_BLOCK_RX.search(text)
        if m2:
            out["Quantity"] = _normalize_volume(m2.group(1) + " " + m2.group(2))
            out["Volume"] = _normalize_volume(m2.group(3) + " " + m2.group(4))
            out["Net Weight"] = _normalize_weight(m2.group(5) + " " + m2.group(6))
            out["Gross Weight"] = _normalize_weight(m2.group(7) + " " + m2.group(8))

    m = PRODUCT_CODE_RX.search(text); out["Product Code"] = _clean(m.group(1)) if m else ""
    m = ERG_RX.search(text); out["ERG"] = _clean(m.group(1)) if m else ""
    m = COMPARTMENT_RX.search(text); out["Compartment Number"] = _clean(m.group(1)) if m else ""
    m = FREIGHT_CLASS_RX.search(text); out["Freight Class"] = _clean(m.group(1)) if m else ""
    return out

def extract_split_fields(text: str) -> Dict[str, str]:
    """Handle colon-merged fields like 'Compartment Number : 1 Freight Class : 85'."""
    out = {}
    for label, rx in {
        "Compartment Number": COMPARTMENT_RX,
        "Freight Class": FREIGHT_CLASS_RX,
    }.items():
        m = rx.search(text)
        if m:
            out[label] = _clean(m.group(1))
    return out

def extract_hazmat(text: str) -> Dict[str, str]:
    """Extract Hazmat Info + UN Number + Hazard Class if present."""
    out = {"Hazmat Info": "", "UN Number": "", "Hazard Class": ""}
    m = HAZMAT_RX.search(text)
    if not m:
        return out
    val = m.group(1).strip()
    out["Hazmat Info"] = val
    u = re.search(r"(UN[0-9]{3,4})", val, re.I)
    if u: out["UN Number"] = u.group(1).upper()
    c = re.search(r"(Class\s*\d+)", val, re.I)
    if c: out["Hazard Class"] = c.group(1).replace(" ", "")
    return out

def extract_bol_all(text: str) -> Dict[str, str]:
    """Run all BOL extractors and merge results."""
    data = {}
    data.update(extract_headline_fields(text))
    data.update(extract_addresses(text))
    data.update(extract_table_fields(text))
    data.update(extract_split_fields(text))
    data.update(extract_hazmat(text))
    return data
