# ETRMV5/utils/bol_formatter.py
from __future__ import annotations
import re
from typing import Dict, Any, Optional, List, Tuple

def _get(d: Dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""

def _split_phone_fax(s: str) -> Tuple[str, str]:
    # Handles "Phone: 406-... Fax: 317-..."
    phone, fax = "", ""
    if not s:
        return phone, fax
    m_phone = re.search(r"(?:Phone[:\s]*)?(\+?[0-9][0-9\-\s\(\)]{6,})", s, re.IGNORECASE)
    if m_phone:
        phone = m_phone.group(1).strip()
    m_fax = re.search(r"Fax[:\s]*([0-9\-\s\(\)]+)", s, re.IGNORECASE)
    if m_fax:
        fax = m_fax.group(1).strip()
    return phone, fax

def _address_lines(a: str) -> List[str]:
    if not a:
        return []
    # Keep commas; split on common separators
    a = re.sub(r"\s{2,}", " ", a)
    parts = [p.strip(" ,") for p in re.split(r"[;|]\s*|\n+", a) if p.strip(" ,")]
    # If still one long line, break by common comma groups
    if len(parts) <= 1:
        parts = [x.strip() for x in a.split(",") if x.strip()]
    return parts

def build_bol_structure(ex: Dict[str, Any]) -> Dict[str, Any]:
    """Builds a structured dict ready for formatting."""
    struct: Dict[str, Any] = {"company": {}, "order": {}, "addresses": {}, "transport": {}, "product": {}, "notes": {}, "timestamps": {}}

    # Company (Shipper)
    shipper = _get(ex, "ShipperNameAddress", "Shipper", "MontanaRenewables,LLC")
    phonefax = _get(ex, "Phone")
    phone, fax = _split_phone_fax(phonefax)
    doc_type = _get(ex, "www.calumetspecialty.com")
    struct["company"] = {
        "shipper": shipper,
        "phone": phone,
        "fax": fax,
        "doc_type": doc_type or "Straight Bill of Lading (Not Negotiable)"
    }

    # Order & Shipment
    struct["order"] = {
        "po": _get(ex, "PO Number", "PurchaseOrderNumber"),
        "order_no": _get(ex, "Order Number", "CommodityCode", "STCC"),
        "bol_no": _get(ex, "BOL Number", "ShippersBOLNo"),
        "shipment_no": _get(ex, "ShipmentNo.", "Shipment No.", "ShippersBOLNo"),
        "est_arrival": _get(ex, "Est.ArrivalDate", "ArrivalDate"),
        "ship_date": _get(ex, "Shipment Date", "LoadDate", "ShippingDate"),
        "carrier": _get(ex, "Carrier", "CarrierName"),
        "terms": _get(ex, "Shipping Terms", "FreightTerm"),
        "route": _get(ex, "Route"),
    }

    # Addresses
    struct["addresses"] = {
        "ship_to": _address_lines(_get(ex, "Shipping To")),
        "ship_from": _address_lines(_get(ex, "Shipping From", "Origin", "ShipperNameAddress")),
        "sold_to": _address_lines(_get(ex, "Sold To")),
        "freight_billing_to": _address_lines(_get(ex, "Freight Billing To", "BillTo")),
        "epa_id": _get(ex, "EPA ID"),
        "epa_company_id": _get(ex, "EPA COMPANY ID"),
    }

    # Transport
    seals = []
    seal_block = _get(ex, "Seal Numbers", "SealNumber", "Seal No", "Seal")
    if seal_block:
        seals = [s.strip() for s in re.split(r"[;,/ ]+", seal_block) if s.strip()]
    struct["transport"] = {
        "delivery_no": _get(ex, "Delivery Number", "DocumentRefNumber"),
        "stage": _get(ex, "Stage", "StageTruckContainerRailSeal"),
        "truck_id": _get(ex, "Truck ID", "VehicleNumber"),
        "container_id": _get(ex, "Container ID", "ContainerNumber"),
        "rail_car_id": _get(ex, "Rail Car ID"),
        "seal_numbers": seals,
        "equipment_desc": _get(ex, "Equipment Description", "ModeOfTransport"),
    }

    # Product
    struct["product"] = {
        "hazmat_id": _get(ex, "Hazmat ID", "HazmatInformation", "UNHazmatCode"),
        "product_code": _get(ex, "Product Code", "CommodityCode"),
        "batch": _get(ex, "BatchNumber", "Batch", "Batch #"),
        "batch_alt": _get(ex, "Batch #"),
        "api_gravity": _get(ex, "API Gravity", "Gravity"),
        "compartment": _get(ex, "Compartment Number"),
        "freight_class": _get(ex, "Freight Class"),
        "quantity_volume": _get(ex, "Quantity / Volume", "Gross Volume", "NetGallons", "GrossGallons", "ProductDetails"),
        "net_weight": _get(ex, "Net Weight"),
        "gross_weight": _get(ex, "Gross Weight"),
        "gross_volume": _get(ex, "Gross Volume"),
        "temperature_f": _get(ex, "Load Temperature", "Temperature"),
        "erg": _get(ex, "ERG"),
        "stcc": _get(ex, "STCC", "Order Number"),
        "fuel_d_code": _get(ex, "FUEL D-CODE", "Fuel D-Code"),
        "rin_assignment": _get(ex, "RIN Assignment Code"),
        "buy_sell_reason": _get(ex, "BUY/SELLREASONCODE", "Buy/Sell Reason Code"),
        "fuel_product_designation": _get(ex, "Fuel Product Designation", "FUEL PRODUCT DESIGNATION Renewable Diesel (\"RD99\")"),
        "canada_cfr": _get(ex, "Canada CFR"),
        "seller_company_rfs_id": _get(ex, "SELLER COMPANY RFS ID"),
        "seller_facility_rfs_id": _get(ex, "SELLER FACILITY RFS ID"),
        "un_number": _get(ex, "UNNumber"),
        "haz_class": _get(ex, "HazardClass"),
    }

    # Notes
    struct["notes"] = {
        "bol_notes": _get(ex, "Delivery Receipt", "Notes", "www.calumetspecialty.com"),
    }

    # Timestamps
    struct["timestamps"] = {
        "printed_on": _get(ex, "Printed"),
        "delivery_receipt_date": _get(ex, "Delivery Receipt Date"),
    }

    return struct


def render_bol_markdown(s: Dict[str, Any]) -> str:
    lines: List[str] = []
    c = s.get("company", {})
    o = s.get("order", {})
    a = s.get("addresses", {})
    t = s.get("transport", {})
    p = s.get("product", {})
    tm = s.get("timestamps", {})
    n = s.get("notes", {})

    # Header
    shipper_line = c.get("shipper") or ""
    lines.append("📄 **Extracted Fields & Values**\n")
    if shipper_line:
        lines.append(f"**Company (Shipper):** {shipper_line}")
    phone, fax = c.get("phone"), c.get("fax")
    if phone:
        lines.append(f"**Phone:** {phone}")
    if fax:
        lines.append(f"**Fax:** {fax}")
    if c.get("doc_type"):
        lines.append(f"**Document Type:** {c['doc_type']}")

    # Order
    lines.append("\n🔢 **Order & Shipment Details**")
    if o.get("po"): lines.append(f"- **PO Number:** {o['po']}")
    if o.get("order_no"): lines.append(f"- **Order Number:** {o['order_no']}")
    if o.get("bol_no"): lines.append(f"- **BOL Number:** {o['bol_no']}")
    if o.get("shipment_no"): lines.append(f"- **Shipment No.:** {o['shipment_no']}")
    if o.get("est_arrival"): lines.append(f"- **Estimated Arrival Date:** {o['est_arrival']}")
    if o.get("ship_date"): lines.append(f"- **Shipment Date:** {o['ship_date']}")
    if o.get("carrier"): lines.append(f"- **Carrier:** {o['carrier']}")
    if o.get("terms"): lines.append(f"- **Shipping Terms:** {o['terms']}")
    if o.get("route"): lines.append(f"- **Route:** {o['route']}")

    # Addresses
    lines.append("\n📍 **Addresses**")
    if a.get("ship_to"):
        lines.append("**Shipping To:**")
        lines += [f"{ln}" for ln in a["ship_to"]]
    if a.get("ship_from"):
        lines.append("\n**Shipping From:**")
        lines += [f"{ln}" for ln in a["ship_from"]]
    if a.get("sold_to"):
        lines.append("\n**Sold To:**")
        lines += [f"{ln}" for ln in a["sold_to"]]
    if a.get("freight_billing_to"):
        lines.append("\n**Freight Billing To:**")
        lines += [f"{ln}" for ln in a["freight_billing_to"]]
    if a.get("epa_id"):
        lines.append(f"**EPA ID:** {a['epa_id']}")
    if a.get("epa_company_id"):
        lines.append(f"**EPA Company ID:** {a['epa_company_id']}")

    # Transport
    lines.append("\n🚛 **Delivery & Transport**")
    if t.get("delivery_no"): lines.append(f"- **Delivery Number:** {t['delivery_no']}")
    if t.get("stage"): lines.append(f"- **Stage:** {t['stage']}")
    if t.get("truck_id"): lines.append(f"- **Truck ID:** {t['truck_id']}")
    if t.get("container_id"): lines.append(f"- **Container ID:** {t['container_id']}")
    if t.get("rail_car_id"): lines.append(f"- **Rail Car ID:** {t['rail_car_id']}")
    if t.get("seal_numbers"):
        lines.append(f"- **Seal Numbers:** {', '.join(t['seal_numbers'])}")

    # Product
    lines.append("\n⚗️ **Product Information**")
    if p.get("hazmat_id"): lines.append(f"- **Hazmat ID:** {p['hazmat_id']}")
    if p.get("quantity_volume"): lines.append(f"- **Quantity / Volume:** {p['quantity_volume']}")
    if p.get("net_weight"): lines.append(f"- **Net Weight:** {p['net_weight']}")
    if p.get("gross_weight"): lines.append(f"- **Gross Weight:** {p['gross_weight']}")
    if p.get("gross_volume"): lines.append(f"- **Gross Volume:** {p['gross_volume']}")
    if p.get("product_code"): lines.append(f"- **Product Code:** {p['product_code']}")
    if p.get("batch"): lines.append(f"- **Batch:** {p['batch']}")
    if p.get("api_gravity"): lines.append(f"- **API Gravity:** {p['api_gravity']}")
    if p.get("compartment"): lines.append(f"- **Compartment Number:** {p['compartment']}")
    if p.get("freight_class"): lines.append(f"- **Freight Class:** {p['freight_class']}")
    if p.get("temperature_f"): lines.append(f"- **Load Temperature:** {p['temperature_f']} °F")
    if p.get("haz_class"): lines.append(f"- **Hazmat Info:** {p['un_number']}, DIESEL FUEL, {p['haz_class']}, PG||" if p.get("un_number") else f"- **Hazmat Info:** {p['haz_class']}")
    if p.get("erg"): lines.append(f"- **ERG:** {p['erg']}")
    if p.get("stcc"): lines.append(f"- **STCC:** {p['stcc']}")
    if p.get("batch_alt"): lines.append(f"- **Batch #:** {p['batch_alt']}")
    if p.get("equipment_desc"): lines.append(f"- **Equipment Description:** {p['equipment_desc']}")
    if p.get("fuel_d_code"): lines.append(f"- **Fuel D-Code:** {p['fuel_d_code']}")
    if p.get("buy_sell_reason"): lines.append(f"- **Buy/Sell Reason Code:** {p['buy_sell_reason']}")
    if p.get("fuel_product_designation"): lines.append(f"- **Fuel Product Designation:** {p['fuel_product_designation']}")
    if p.get("canada_cfr"): lines.append(f"- **Canada CFR:** {p['canada_cfr']}")
    if p.get("seller_company_rfs_id"): lines.append(f"- **Seller Company RFS ID:** {p['seller_company_rfs_id']}")
    if p.get("seller_facility_rfs_id"): lines.append(f"- **Seller Facility RFS ID:** {p['seller_facility_rfs_id']}")

    # Notes
    lines.append("\n📝 **BOL Notes**")
    if n.get("bol_notes"):
        lines.append(f"{n['bol_notes']}")

    # Timestamps
    lines.append("\n📅 **Timestamps**")
    if tm.get("printed_on"): lines.append(f"- **Printed On:** {tm['printed_on']}")
    if tm.get("delivery_receipt_date"): lines.append(f"- **Delivery Receipt Date:** {tm['delivery_receipt_date']}")

    return "\n".join(lines).strip()
