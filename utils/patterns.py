import re

# ----------------- Fields for BOL Extraction (canonical names) -----------------
# Keep your existing set for compatibility. Downstream you can alias to ProductName / ShipTo / ModeOfTransport if needed.
FIELDS = [
    "Product", "Origin", "Destination", "Shipper",
    "ShippersBOLNo", "LoadDate", "MOT", "Ship To",
    "Seal No", "Car No", "HS Code", "Contract Number",
    "Gross Weight", "Net Weight"
]

# Common header tokens used to avoid grabbing header lines as values
_HEADER_TOKENS = {
    "hazmat", "id", "product", "shipped", "qty", "quantity", "volume",
    "net", "wt", "gross", "weight", "uom", "package", "description"
}

def _looks_like_table_header(s: str) -> bool:
    toks = re.findall(r"[A-Za-z]+", (s or "").lower())
    return sum(t in _HEADER_TOKENS for t in toks) >= 4

# ----------------- Regex Patterns -----------------
PATTERNS = {
    # ----------------- Product -----------------
    # Case A: Table header "Hazmat ID  Product  Shipped Qty ..." then first data row;
    # capture col2 (product) from the next line.
    "Product": re.compile(
        r"""
        (?isx)
        # A) Header + first data row (loose spacing/case)
        ^\s*hazmat\s*id\s+product\s+shipped\s*qty.*?$      # header line
        \s*\n                                             # next line = first data row
        \s*\S+\s+                                         # col1 (Hazmat ID) -> skip
        ([A-Za-z0-9][A-Za-z0-9\-()/]{1,})                 # col2 (Product) -> capture
        (?!.*?\n\s*hazmat)                                # avoid re-matching header noise
        |
        # B) Key-value lines: "Product: RD99C", "Commodity: ULSD15", "Code: RD99C"
        ^\s*(?:Product|Product\s*Name|Commodity|Code)\b[:\s-]*([A-Za-z0-9 /\-()/]+)
        |
        # C) Table column label on same line (Product <sep> value)
        ^\s*Product\s*[:|\-\u2013]\s*([A-Za-z0-9][A-Za-z0-9\-()/ ]+)
        """,
        re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE
    ),

    # ----------------- Parties / Addresses -----------------
    "Origin": re.compile(
        r"""(?imx)
        ^\s*(?:Origin|Shipping\s*From|Ship\s*From|From)\b[:\s-]*([^\n|]+)
        """
    ),
    "Destination": re.compile(
        r"""(?imx)
        ^\s*(?:Destination|Shipping\s*To|Ship\s*To|To)\b[:\s-]*([^\n|]+)
        """
    ),
    "Shipper": re.compile(
        r"""(?imx)
        ^\s*(?:Shipper|Consignor|Seller)\b[:\s-]*([^\n|]+)
        """
    ),
    "Ship To": re.compile(
        r"""(?imx)
        ^\s*(?:Ship\s*To|Shipping\s*To|Consignee|Sold\s*To)\b[:\s-]*([^\n|]+)
        """
    ),

    # ----------------- BOL Number / Date -----------------
    "ShippersBOLNo": re.compile(
        r"""(?ix)
        (?:shipper'?s?\s*)?
        (?:bill\s*of\s*lading|bol|b\.o\.l\.)       # BOL label variants
        \s*(?:no\.?|number|\#)?\s*[:\-]?\s*        # <-- escape the hash in verbose mode
        ([A-Z0-9][A-Z0-9\-_./]{3,})                # value (min len 4)
        """
    ),
    "LoadDate": re.compile(
        r"""(?imx)
        ^\s*(?:BOL\s*Date|Bill\s*of\s*Lading\s*Date|Shipment\s*Date|Ship\s*Date|Date\s*of\s*Shipment|Printed)\b
        [:,\s-]*
        (                             # Capture common date formats
            (?:[0-3]?\d[\/\-\s][01]?\d[\/\-\s](?:\d{2}|\d{4}))   # dd/mm/yyyy or mm-dd-yy
            |
            (?:\d{4}[\/\-\s][01]?\d[\/\-\s][0-3]?\d)            # yyyy-mm-dd
        )
        """
    ),

    # ----------------- Mode of Transport -----------------
    "MOT": re.compile(
        r"""(?imx)
        ^\s*(?:Mode\s*of\s*Transport|Transportation\s*Mode|Mode|MOT|Equipment\s*Description)\b[:\s-]*
        ([A-Za-z][A-Za-z\s\-\/]+)
        """
    ),

    # ----------------- Extended Fields -----------------
    "Seal No": re.compile(
        r"""(?ix)
        \b(?:Seal|Seals?)\s*(?:No\.?|Number|No[’']?s?)\b[:\s\-]*([A-Za-z0-9\-]+)
        """
    ),
    "Car No": re.compile(
        r"""(?ix)
        \b(?:Car|Rail\s*Car|Railcar|Container)\s*(?:No\.?|Number)?\b[:\s\-]*([A-Za-z0-9\- ]+)
        """
    ),
    "HS Code": re.compile(
        r"""(?ix)
        \b(?:Harmonized\s*Code|HS\s*Code|HS)\b\s*[-:]*\s*([0-9\.]+)
        """
    ),
    "Contract Number": re.compile(
        r"""(?ix)
        \b(?:Contract\s*Number|Sales\s*Contract\s*(?:No\.?|Number)?)\b[:\s\-]*([A-Za-z0-9\-]+)
        """
    ),
    "Gross Weight": re.compile(
        r"""(?ix)
        \b(?:Gross\s*Weight|Total\s*Weight)\b[^0-9]*([0-9,\.]+\s*(?:KG|KGS|LB|LBS))
        """
    ),
    "Net Weight": re.compile(
        r"""(?ix)
        \b(?:Net\s*Weight)\b[^0-9]*([0-9,\.]+\s*(?:KG|KGS|LB|LBS))
        """
    ),
}

# Convenience: expose label regexes for address merging (used by extraction agent)
OriginLabel       = re.compile(r"(?i)\b(shipping\s*from|ship\s*from|from|origin)\b[:\s-]*")
DestinationLabel  = re.compile(r"(?i)\b(ship\s*to|shipping\s*to|sold\s*to|to|destination)\b[:\s-]*")
ShipperLabel      = re.compile(r"(?i)\b(shipper|consignor|seller)\b[:\s-]*")
ShipToLabel       = re.compile(r"(?i)\b(ship\s*to|shipping\s*to|consignee|sold\s*to)\b[:\s-]*")

# Backward compatibility map used by code paths that access patterns by key
PATTERNS.update({
    "OriginLabel": OriginLabel,
    "DestinationLabel": DestinationLabel,
    "ShipperLabel": ShipperLabel,
    "ShipToLabel": ShipToLabel,
})

# ✅ Compatibility Map
REGEX_MAP = {field: pattern.pattern for field, pattern in PATTERNS.items()}

# ----------------- Quick Tester -----------------
def test_patterns(sample_text: str, strict: bool = True):
    """
    Returns first capture group value per field or 'N/A'.
    Set strict=False to compile from REGEX_MAP strings (debugging).
    """
    results = {}
    patterns_to_use = PATTERNS if strict else {f: re.compile(p) for f, p in REGEX_MAP.items()}
    for field, regex in patterns_to_use.items():
        if field.endswith("Label"):   # skip helper label patterns in tester
            continue
        m = regex.search(sample_text)
        val = (m.group(1).strip() if m and m.lastindex else (m.group(0).strip() if m else None))
        # Guard against header lines on Product
        if field == "Product" and val and _looks_like_table_header(val):
            val = None
        results[field] = val if val else "N/A"
    return results


if __name__ == "__main__":
    sample = """
    Shippers BOL No. 044996SH
    ORDER NO - SH20250620003
    Harmonized Code - 2901.10.1000
    Sales Contract Number - IMP00063PS
    Importers Business Number - 75-28-5
    Car No: SHQX 051719
    Ship Date: 06/15/2025
    Destination: NANTICOKE, ON
    Origin: SARNIA, ON
    Seal No's: C812336
    Gross Weight: 65,587.647 KG
    Net Weight: 144,596 LBS

    Hazmat ID    Product      Shipped Qty
    UN1203       RD99C        42000
    """
    from pprint import pprint
    print("🔍 Strict Match:")
    pprint(test_patterns(sample, strict=True))
