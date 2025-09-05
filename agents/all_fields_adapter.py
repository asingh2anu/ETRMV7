# V6/ETRMV5/agents/all_fields_adapter.py
from __future__ import annotations
import re
from typing import Dict, Any, List, Tuple

from .template_agent import TemplateAgent
from .field_agent import FieldAgent
from .extraction_agent import ExtractionAgent

# ---------- tiny helpers ----------
def _oneline(s: str) -> str:
    import re as _re
    return _re.sub(r"\s+", " ", (s or "")).strip()

def _split_name_address(block: str) -> Tuple[str, str]:
    if not block:
        return "", ""
    lines = [l.strip() for l in block.splitlines() if l.strip()]
    if not lines:
        return "", ""
    name = lines[0]
    addr = " ".join(lines[1:]) if len(lines) > 1 else ""
    return name, _oneline(addr)

def _safe(d: Dict[str, Any], k: str) -> str:
    v = d.get(k) or ""
    if isinstance(v, (list, tuple)):
        return " ".join([_oneline(x) for x in v if x])
    return _oneline(str(v))

# ---------- flat -> nested mapping ----------
def map_bol_to_nested(kv: Dict[str, Any], full_text: str) -> Dict[str, Any]:
    """
    Reshape your ExtractionAgent flat dictionary into the nested JSON schema:
    document_type, shipper_header, parties, identifiers, shipment, equipment,
    product, weights_volumes, notes, print_info
    """
    shipper = _safe(kv, "ShipperNameAddress") or _safe(kv, "Origin")
    consig = _safe(kv, "ConsigneeNameAddress") or _safe(kv, "Destination")
    origin = _safe(kv, "Origin")
    dest = _safe(kv, "Destination")

    shipper_name, shipper_addr = _split_name_address(shipper)
    consig_name, consig_addr = _split_name_address(consig)

    product = _safe(kv, "ProductName") or _safe(kv, "Product")
    bol_no = _safe(kv, "BOLNo") or _safe(kv, "BOLNumber") or _safe(kv, "Actual BOL number")
    bol_date = _safe(kv, "BillOfLadingDate") or _safe(kv, "BOLDate") or _safe(kv, "Actual BOL Date")
    mot = _safe(kv, "ModeOfTransport")

    out: Dict[str, Any] = {
        "document_type": "Straight Bill of Lading (Not Negotiable)",

        "shipper_header": {
            "company": shipper_name or None,
            "address": shipper_addr or None,
            "phone": None,
            "fax": None,
            "website": None,
            "source": ""
        },

        "parties": {
            "shipping_to": {"name": consig_name, "address": consig_addr, "source": ""},
            "shipping_from": {"name": shipper_name, "address": shipper_addr, "source": ""},
            "sold_to": {"name": "", "address": "", "source": ""},
            "freight_billing_to": {"name": "", "address": "", "source": ""},
        },

        "identifiers": {
            "po_number": _safe(kv, "PONumber") or _safe(kv, "PO Number"),
            "order_number": _safe(kv, "OrderNumber") or _safe(kv, "SalesOrderNumber"),
            "bol_number": bol_no or None,
            "shipment_number": _safe(kv, "ShipmentNumber"),
            "delivery_number": _safe(kv, "DeliveryNumber"),
            "product_code": product or None,
            "stcc": _safe(kv, "STCC"),
            "erg": _safe(kv, "ERG"),
            "batch_number": _safe(kv, "BatchNumber") or _safe(kv, "Batch"),
            "additional_batch": _safe(kv, "LotNumber") or _safe(kv, "AdditionalBatch"),
            "source": ""
        },

        "shipment": {
            "estimated_arrival_date": _safe(kv, "EstimatedArrivalDate"),
            "shipment_date": bol_date or None,
            "carrier_code_and_name": _safe(kv, "Carrier"),
            "shipping_terms": _safe(kv, "ShippingTerms"),
            "route": _safe(kv, "Route"),
            "equipment_description": mot or None,
            "source": ""
        },

        "equipment": {"stages": [], "source": ""},

        "product": {
            "hazmat_id": _safe(kv, "HazmatID"),
            "product": product or None,
            "hazmat_info": _safe(kv, "HazmatInfo"),
            "designation": _safe(kv, "ProductDetails"),
            "canada_cfr": _safe(kv, "CanadaCFR"),
            "api_gravity": _safe(kv, "APIGravity"),
            "load_temperature_f": _safe(kv, "LoadTemperature"),
            "compartment_number": _safe(kv, "CompartmentNumber"),
            "freight_class": _safe(kv, "FreightClass"),
            "source": ""
        },

        "weights_volumes": {
            "shipped_qty_volume": _safe(kv, "ShippedQty"),
            "net_weight": _safe(kv, "NetWeight"),
            "gross_weight": _safe(kv, "GrossWeight"),
            "gross_volume": _safe(kv, "GrossVolume"),
            "source": ""
        },

        "notes": {
            "bol_notes": [],
            "regulatory_statement": _safe(kv, "RegulatoryStatement"),
            "chemtrec": [],
            "cautions": [],
            "source": ""
        },

        "print_info": {
            "printed_timestamp": _safe(kv, "PrintedTimestamp") or "",
            "pages": None,
            "source": ""
        }
    }

    # Try to enrich equipment from a common row pattern if present
    m = re.search(
        r"Stage\s+Truck ID\s+Container ID\s+Rail Car ID\s+Seal Number.*?(?P<row>.+)$",
        full_text, flags=re.I | re.M | re.S
    )
    if m:
        row = m.group("row").strip().splitlines()[0] if m.group("row").strip().splitlines() else ""
        parts = re.split(r"\s{2,}", row)
        if len(parts) >= 5:
            stage = re.search(r"\d{3,4}", parts[0])
            stage = stage.group(0) if stage else ""
            truck = parts[1].strip()
            container = parts[2].strip()
            rail = parts[3].strip()
            seals = re.findall(r"[A-Z0-9\-]+", parts[4])
            out["equipment"]["stages"] = [{
                "stage": stage, "truck_id": truck, "container_id": container,
                "rail_car_id": rail, "seal_numbers": seals
            }]

    return out

# ---------- Orchestrator ----------
class AllFieldsAdapter:
    """
    Non-breaking adapter: reuses your agents and only maps outputs to the nested JSON.
    """
    def __init__(self, excel_path: str = "ETRM VALIDATION.xlsx", pdf_dir: str = "."):
        self.template_agent = TemplateAgent()
        self.field_agent = FieldAgent(excel_path=excel_path)
        self.extraction_agent = ExtractionAgent(excel_path=excel_path, pdf_dir=pdf_dir)

    def extract_all(self, pdf_path: str) -> Dict[str, Any]:
        # 1) Template + full text (your existing pipeline)
        tmpl_info = self.template_agent.detect_template(pdf_path)
        template = (tmpl_info.get("template") or "BOL").upper()
        full_text = self.template_agent.extract_text(pdf_path)

        # 2) Use your ExtractionAgent’s BOL fast path when template is BOL (already present in your code)
        if template == "BOL":
            kv = self.extraction_agent.extract_bol_fields(pdf_path)
        else:
            # Fallback: still use your extractor (keeps logic unchanged)
            kv = self.extraction_agent.extract_bol_fields(pdf_path)

        # 3) Map to nested JSON required by UI
        return map_bol_to_nested(kv, full_text)
