
import re

def classify(text: str) -> str:
    t = text.lower()
    if "benzene certification" in t or "quality certificate" in t:
        return "QUALITY_CERT"
    if "bill of lading for individual shipment" in t and "edi status" in t:
        return "BOL_ITC"
    if "straight bill of lading" in t:
        return "BOL_STRAIGHT"
    if "rail car" in t and "stage/truck/container/rail/seal" in t:
        return "BOL_RAIL_SIMPLE"
    return "UNKNOWN"
