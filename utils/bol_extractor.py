# utils/bol_extractor.py
import re
from typing import Dict, Optional
import pdfplumber

def _clean(s: str) -> str:
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s.strip()

def _capture_block(text: str, start_label: str, next_labels: list) -> Optional[str]:
    start = text.find(start_label)
    if start == -1:
        return None
    after = text[start + len(start_label):]
    cut_positions = [pos for lab in next_labels if (pos := after.find(lab)) != -1]
    end = min(cut_positions) if cut_positions else len(after)
    return _clean(after[:end])

def parse_bol(pdf_path: str) -> Dict[str, Optional[str]]:
    with pdfplumber.open(pdf_path) as pdf:
        all_text = [(p.extract_text() or "") for p in pdf.pages]
    text = _clean("\n".join(all_text))

    def rx(pat, flags=re.IGNORECASE|re.MULTILINE):
        return re.search(pat, text, flags)

    # BOL / Shipment numbers
    bol = None
    for pat in [
        r"\bBOL Number:\s*([A-Z0-9\-]+)",
        r"\bShipment No\.\s*:\s*([A-Z0-9\-]+)",
        r"\bShipment No\b.*?([0-9]{7,})"
    ]:
        m = rx(pat)
        if m:
            bol = m.group(1).strip(); break

    # Load date (prefer Shipment Date)
    load_date = None
    for pat in [
        r"\bShipment Date\s*:\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
        r"\bShipment Date\s*:\s*([0-9]{2}-[0-9]{2}-[0-9]{4})",
        r"\bPrinted:\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
        r"\bPrinted:\s*([0-9]{2}-[0-9]{2}-[0-9]{4})",
        r"\b(\d{2}/\d{2}/\d{4})\b(?=.*Authorized Name)"
    ]:
        m = rx(pat)
        if m:
            load_date = m.group(1); break

    # Address blocks
    first_hit = min([text.find(l) for l in ["Shipping To:", "Shipping From:", "Sold To:", "Freight Billing To:"] if text.find(l) != -1] or [-1])
    ship_section = text[first_hit:] if first_hit != -1 else text

    ship_to   = _capture_block(ship_section, "Shipping To:",       ["Shipping From:", "Sold To:", "Freight Billing To:", "Delivery Number", "Hazmat"])
    ship_from = _capture_block(ship_section, "Shipping From:",     ["Sold To:", "Freight Billing To:", "Delivery Number", "Hazmat"])
    sold_to   = _capture_block(ship_section, "Sold To:",           ["Freight Billing To:", "Delivery Number", "Hazmat"])
    bill_to   = _capture_block(ship_section, "Freight Billing To:",["Delivery Number", "Hazmat", "BOL Notes", "Stage Truck ID", "Straight Bill"])

    # Purchase order / delivery number
    po = None
    m = rx(r"\bDelivery Number\s*\n?([A-Z0-9\-]+)")
    if m:
        po = m.group(1).strip()
    if not po:
        m = rx(r"\bPO Number:\s*([A-Z0-9\- ]+)")
        if m:
            po = m.group(1).strip()

    # Hazmat info
    haz_line = None
    m = rx(r"Hazmat Info\s*:\s*([^\n]+)")
    if m:
        haz_line = m.group(1).strip()

    un_number, hazard_class, product_name = None, None, None
    if haz_line:
        m = re.search(r"(UN[0-9]{3,4})", haz_line, re.IGNORECASE)
        if m: un_number = m.group(1).upper()
        m = re.search(r"(Class ?\d(?:,\s*PG[^\s|]+)?)", haz_line, re.IGNORECASE)
        if m: hazard_class = m.group(1).replace(" ", "")
        if "DIESEL" in haz_line.upper():
            product_name = "Renewable Diesel (RD99), 15 ppm sulfur max"

    # Product code (e.g., RD99C)
    product_code = None
    m = rx(r"\b([A-Z]{2}\d{2}C)\b")
    if m:
        product_code = m.group(1).upper()

    def brief(block: Optional[str]) -> Optional[str]:
        if not block: return None
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        return ", ".join(lines[:5]) if lines else None

    consignee = brief(sold_to) or brief(bill_to)
    shipper_addr = brief(ship_from)

    shipper_id = None
    m = rx(r"SELLER COMPANY RFS ID:\s*([0-9]+)")
    if m:
        shipper_id = f"SELLER COMPANY RFS ID: {m.group(1)}"

    return {
        "ShippersBOLNo": bol,
        "LoadDate": load_date,
        "Origin": ship_from,
        "Destination": ship_to,
        "ProductName": product_name or "Renewable Diesel",
        "UNNumber": un_number,
        "HazardClass": hazard_class,
        "ConsigneeNameAddress": consignee,
        "ShipperNameAddress": shipper_addr,
        "PurchaseOrderNumber": po,
        "Product": product_code or "RD99C",
        "Shipper": shipper_id or "SELLER COMPANY RFS ID: 1876",
    }
