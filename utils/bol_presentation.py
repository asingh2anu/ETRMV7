
from typing import Dict, Any

# Build a structured 'pretty' map grouped into sections. We DO NOT rename original keys—
# we copy values under human sections for viewing only.
def build_bol_field_map(raw: Dict[str, Any]) -> Dict[str, Any]:
    raw = raw or {}
    sections = {
        "Document Information": {},
        "Parties": {},
        "Shipment & Routing": {},
        "Product & Hazmat": {},
        "Quantities & Weights": {},
        "Railcars / Seals": {},
        "Emergency Contacts": {},
        "Notes": {},
    }
    # Simple heuristic placement based on key substrings
    for k, v in raw.items():
        kl = k.lower()
        if any(s in kl for s in ["bol number", "shipment no", "printed", "date and time", "bol date", "shipment date", "order number", "reference", "revision"]):
            sections["Document Information"][k] = v
        elif any(s in kl for s in ["shipper", "consignee", "sold to", "freight billing", "importer", "exporter", "notify party", "in care of", "ship from", "ship to", "customer", "vendor"]):
            sections["Parties"][k] = v
        elif any(s in kl for s in ["route", "origin", "destination", "car no", "railcar number", "rail car", "transmission railroad", "rr contract", "via"]):
            sections["Shipment & Routing"][k] = v
        elif any(s in kl for s in ["product", "hazard", "hazmat", "stcc", "un ", "un#", "cas", "harmonized", "fuel", "api gravity", "gravity", "erg"]):
            sections["Product & Hazmat"][k] = v
        elif any(s in kl for s in ["gross weight", "net weight", "net gallons", "net barrels", "liters", "volume", "weight", "density", "temperature", "load temperature", "tare"]):
            sections["Quantities & Weights"][k] = v
        elif any(s in kl for s in ["seal", "stage/truck/container/rail/seal"]):
            sections["Railcars / Seals"][k] = v
        elif any(s in kl for s in ["emergency", "chemtrec", "erap", "canada 24-hour number"]):
            sections["Emergency Contacts"][k] = v
        else:
            sections["Notes"][k] = v
    # Drop empty sections
    return {sec: data for sec, data in sections.items() if data}

def render_bol_markdown_from_map(pretty: Dict[str, Any]) -> str:
    lines = []
    for sec, data in pretty.items():
        lines.append(f"## {sec}")
        for k, v in data.items():
            lines.append(f"- **{k}**: {v}")
        lines.append("")
    return "\n".join(lines).strip()
