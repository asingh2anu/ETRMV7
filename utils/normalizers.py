# utils/normalizers.py
import re
from datetime import datetime
from typing import Any, Optional


PRODUCT_AUTOCORRECT = {
    r"\bRD99C\b": "renewal diseal",
    # add more if you need:
    # r"\bRD99\b": "renewal diseal",
    # r"\bRDI\b": "renewal diseal",
}

def normalize_product(raw: str, context: dict | None = None) -> str:
    """Return a normalized product string; does not change other fields."""
    if not raw:
        return raw
    for pat, replacement in PRODUCT_AUTOCORRECT.items():
        if re.search(pat, raw, flags=re.IGNORECASE):
            return replacement
    return raw

DATE_FORMATS = [
    "%d-%m-%Y", "%m-%d-%Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y",
    "%d-%m-%y", "%m-%d-%y", "%d %b %Y", "%d %B %Y"
]

def clean_text(s: Any) -> str:
    if s is None:
        return ""
    s = str(s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()

def only_digits(s: str) -> str:
    return re.sub(r"\D+", "", s or "")

def num_from_text(s: str) -> Optional[float]:
    m = re.search(r"-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?", s or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None

def normalize_date(s: str) -> Optional[str]:
    s = clean_text(s)
    if not s:
        return None
    m = re.search(r"(\d{1,2}[-/ ]\d{1,2}[-/ ]\d{2,4})", s)
    if m:
        s = m.group(1)
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d")
        except Exception:
            continue
    return None
 # utils/normalizers.py  (append this at the end)

NORMALIZERS = {
    # IDs / numbers / dates
    "ShippersBOLNo": only_digits,
    "BOL Number": only_digits,
    "LoadDate": normalize_date,
    "ShippingDate": normalize_date,
    "ArrivalDate": normalize_date,
    "BillOfLadingDate": normalize_date,

    # Carrier / transport
    "CarrierSCAC": clean_text,
    "CarrierName": clean_text,
    "SealNumber": clean_text,
    "ContainerNumber": clean_text,
    "VehicleNumber": clean_text,
    "DriverName": clean_text,
    "DriverLicense": clean_text,

    # Volume / numeric
    "NetGallons": num_from_text,
    "GrossGallons": num_from_text,
    "Temperature": clean_text,
    "Gravity": clean_text,

    # Addresses / parties
    "Origin": clean_text,
    "Destination": clean_text,
    "Shipper": clean_text,
    "Ship To": clean_text,
    "ConsigneeNameAddress": clean_text,
    "ShipperNameAddress": clean_text,
    "BillTo": clean_text,
    "State": clean_text,
    "OriginState": clean_text,
    "DestinationState": clean_text,
    "Country": clean_text,

    # Misc
    "BatchNumber": clean_text,
    "Terminal": clean_text,
    "ModeOfTransport": clean_text,
    "InvoiceNumber": clean_text,
    "DocumentRefNumber": clean_text,
    "Product": clean_text,
    "ProductName": clean_text,
    "Notes": clean_text,
}
