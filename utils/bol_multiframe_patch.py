# ETRMV5/utils/bol_multiframe_patch.py
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
import fitz  # PyMuPDF

# Optional deps
try:
    import pdfplumber  # type: ignore
except Exception:
    pdfplumber = None

try:
    import camelot  # type: ignore
except Exception:
    camelot = None

try:
    import spacy  # type: ignore
except Exception:
    spacy = None

# Optional OCR utilities from your project (used for per-page OCR fallback)
try:
    from utils.ocr_utils import extract_text_from_images  # type: ignore
except Exception:
    extract_text_from_images = None


# ------------------ Pylance-safe wrappers for PyMuPDF Page methods ------------------

def _page_search_for(page: Any, needle: str) -> List["fitz.Rect"]:
    fn = getattr(page, "search_for", None)
    if fn is None:
        return []
    try:
        return fn(needle, quads=False)  # type: ignore[call-arg]
    except TypeError:
        return fn(needle)  # type: ignore[misc]

def _page_get_text(page: Any, mode: str = "text", clip: Optional["fitz.Rect"] = None) -> str:
    fn = getattr(page, "get_text", None)
    if fn is None:
        return ""
    if clip is not None:
        return fn(mode, clip=clip)  # type: ignore[call-arg]
    return fn(mode)  # type: ignore[misc]


# ------------------ Core types ------------------

@dataclass
class PagePayload:
    page_num: int
    text: str


# ------------------ Utilities ------------------

def _has_meaningful_text(s: str) -> bool:
    s_clean = re.sub(r"\s+", " ", s or "").strip()
    return len(s_clean) > 30

def _clean_spaces(s: str) -> str:
    return re.sub(r"\s{2,}", " ", (s or "").strip())

def _normalize_address(addr: str) -> str:
    if not addr:
        return addr
    a = re.sub(r"\s+", " ", addr).strip(" ,")
    a = re.sub(r"[,;]\s*\Z", "", a)
    return a


# ------------------ Full-text reader with OCR fallback ------------------

def read_all_pages_text(pdf_path: str, do_ocr_fallback: bool = True) -> List[PagePayload]:
    payloads: List[PagePayload] = []
    doc = fitz.open(pdf_path)
    try:
        for i in range(len(doc)):
            page = doc.load_page(i)  # type: ignore[attr-defined]
            page_text = _page_get_text(page, "text") or ""

            # OCR fallback if little or no extractable text
            if do_ocr_fallback and not _has_meaningful_text(page_text) and extract_text_from_images is not None:
                pix = page.get_pixmap(dpi=300)  # type: ignore[attr-defined]
                img_bytes = pix.tobytes("png")
                img = Image.open(io.BytesIO(img_bytes))
                ocr_text = extract_text_from_images([img])  # expects Iterable[PIL.Image]
                if _has_meaningful_text(ocr_text):
                    page_text = ocr_text

            payloads.append(PagePayload(page_num=i + 1, text=page_text))
    finally:
        doc.close()
    return payloads


# ------------------ Table extraction ------------------

def extract_tables_all_pages(pdf_path: str) -> List[Dict[str, Any]]:
    tables: List[Dict[str, Any]] = []

    # 1) pdfplumber
    if pdfplumber is not None:
        try:
            with pdfplumber.open(pdf_path) as pdf:
                for pnum, page in enumerate(pdf.pages, start=1):
                    try:
                        page_tables = page.extract_tables() or []
                        for t in page_tables:
                            tables.append({"page_num": pnum, "rows": t})
                    except Exception:
                        continue
        except Exception:
            pass

    # 2) Camelot (lattice then stream)
    if camelot is not None:
        try:
            cam_read = getattr(camelot, "read_pdf", None)
            cam_tables = cam_read(pdf_path, pages="all", flavor="lattice") if cam_read else []
            for t in cam_tables or []:
                tables.append({"page_num": t.page, "rows": t.data})
        except Exception:
            pass
        try:
            cam_read = getattr(camelot, "read_pdf", None)
            cam_tables = cam_read(pdf_path, pages="all", flavor="stream") if cam_read else []
            for t in cam_tables or []:
                tables.append({"page_num": t.page, "rows": t.data})
        except Exception:
            pass

    return tables


# ------------------ Address extraction (regex + spatial) ------------------

def _capture_block_after_heading(text: str, heading_regex: str, next_cues: List[str], max_lines: int = 12) -> Optional[str]:
    lines = text.splitlines()
    pat = re.compile(heading_regex, flags=re.IGNORECASE)
    idxs = [i for i, ln in enumerate(lines) if pat.search(ln)]
    if not idxs:
        return None

    start = idxs[0]
    block: List[str] = []
    next_pat = re.compile(r"|".join(next_cues), flags=re.IGNORECASE) if next_cues else None

    for j in range(start + 1, min(start + 1 + max_lines, len(lines))):
        ln = lines[j].strip()
        if not ln:
            break
        if next_pat is not None and next_pat.search(ln):
            break
        block.append(ln)

    blk = " ".join(block)
    blk = re.sub(r"\s{2,}", " ", blk).strip()
    return blk or None


_HEADING_LABEL = re.compile(
    r"(?:(?:Ship(?:ping)?\s*To)|(?:Ship(?:ping)?\s*From)|Sold\s*To|Bill\s*To|Consignee|Shipper|Freight\s*Billing\s*To)\s*:?",
    flags=re.IGNORECASE
)

def _strip_nested_headings(s: str) -> str:
    s2 = _HEADING_LABEL.sub("", s or "")
    s2 = re.sub(r"\s{2,}", " ", s2).strip(" :")
    return s2


def _extract_four_column_addresses_text(full_text: str) -> Optional[Dict[str, str]]:
    """
    Heuristic full-text parser when the four address labels appear close together.
    """
    lbl = (
        r"Shipping\s*To\s*:\s*(?:\s|\n){0,120}"
        r"Shipping\s*From\s*:\s*(?:\s|\n){0,120}"
        r"Sold\s*To\s*:\s*(?:\s|\n){0,120}"
        r"Freight\s*Billing\s*To\s*:"
    )
    m_hdr = re.search(lbl, full_text, flags=re.IGNORECASE | re.DOTALL)
    if not m_hdr:
        return None

    tail = full_text[m_hdr.end():]

    stop_pat = re.compile(
        r"(?:^|\n)\s*(?:EPA\s+ID|EPA\s+COMPANY\s+ID|Hazmat\s+Info|Gross\s+volume|Product\s+Code|Batch\s*:|STCC\s*:|API\s+Gravity|Compartment\s+Number|Freight\s+Class|Delivery\s+Number|Stage\s+Truck\s*ID|CHEMTREC|Delivery\s+Receipt)",
        flags=re.IGNORECASE
    )
    m_stop = stop_pat.search(tail)
    if m_stop:
        tail = tail[:m_stop.start()]

    def is_noise(s: str) -> bool:
        u = s.upper()
        if any(x in u for x in ["CHEMTREC", "EMERGENCY", "RECEIVED IN GOOD ORDER",
                                "EXPRESSLY WAIVES", "INCLUDING ANY RIGHT TO SEEK"]):
            return True
        if re.fullmatch(r"\d{1,3}", s.strip()):
            return True
        return False

    def is_org(s: str) -> bool:
        u = s.upper()
        return bool(re.search(r"\b(LLC|INC|COMPANY|CORP|CO\.|TRADING|REFINING)\b", u)) or (u == u.strip() and u == u.upper() and len(u.split()) <= 6)

    def is_street(s: str) -> bool:
        return bool(re.match(r"\d+\s+\S+", s))

    def is_cityzip(s: str) -> bool:
        return bool(re.search(r"\b[A-Z]{2}\b.*\d{5}(-\d{4})?\b", s.upper())) or "CANADA" in s.upper() or "USA" in s.upper()

    lines = [ln.strip(" ,") for ln in tail.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not is_noise(ln)]

    buckets: list[list[str]] = [[], [], [], []]
    b = 0
    i = 0
    while i < len(lines) and b < 4:
        ln = lines[i]

        if buckets[b] and any(is_cityzip(x) or ("CANADA" in x.upper() or "USA" in x.upper()) for x in buckets[b]):
            b += 1
            continue

        up = ln.upper()
        if is_org(ln):
            buckets[b].append(ln)
            i += 1
            continue

        if is_street(ln):
            buckets[b].append(ln)
            i += 1
            continue

        if is_cityzip(ln):
            buckets[b].append(ln)
            b += 1
            i += 1
            continue

        if i + 1 < len(lines) and (is_cityzip(ln + " " + lines[i + 1])):
            buckets[b].append(ln + " " + lines[i + 1])
            b += 1
            i += 2
            continue

        if is_org(ln) and buckets[b]:
            b += 1
            continue

        if not buckets[b]:
            buckets[b].append(ln)
        i += 1

    if not all(buckets[j] for j in range(4)):
        paras = [p.strip() for p in re.split(r"\n\s*\n+", tail) if p.strip()]
        if len(paras) >= 4:
            buckets = [[paras[0]], [paras[1]], [paras[2]], [paras[3]]]
        else:
            return None

    def clean_join(parts: list[str]) -> str:
        joined = " ".join(parts)
        return _normalize_address(re.sub(r"\s{2,}", " ", joined).strip(" ,"))

    return {
        "Ship To": clean_join(buckets[0]),
        "Shipper": clean_join(buckets[1]),
        "Sold To": clean_join(buckets[2]),
        "Freight Billing To": clean_join(buckets[3]),
    }


def _extract_four_column_addresses_spatial(pdf_path: str) -> Optional[Dict[str, str]]:
    """
    Spatial extractor: find label rectangles and clip text regions to the right/below each label,
    stopping at the next label's top Y to prevent bleeding.
    """
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None

    try:
        # Use the first page; adjust if your addresses are on another page
        page = doc.load_page(0)  # type: ignore[attr-defined]
        labels_order = ["Shipping To:", "Shipping From:", "Sold To:", "Freight Billing To:"]
        found: Dict[str, fitz.Rect] = {}

        # Find the first occurrence of each label
        for lab in labels_order:
            boxes = _page_search_for(page, lab)
            if boxes:
                found[lab] = boxes[0]

        # Need at least two to compute vertical stop; ideally all four
        if not found:
            return None

        # For each label, define a rectangle to the right and a bit below the label,
        # until the next label's top (min y greater than current)
        results: Dict[str, str] = {}

        page_w, page_h = page.rect.width, page.rect.height  # type: ignore[attr-defined]
        padding_x = 4
        padding_y = 2

        # Build a list of (label, rect, y_top) sorted by label's y
        entries = []
        for lab, r in found.items():
            entries.append((lab, r, r.y0))
        entries.sort(key=lambda x: x[2])

        for idx, (lab, r, _) in enumerate(entries):
            # Next stop Y is the next label's top; else page bottom
            next_y = page_h
            if idx + 1 < len(entries):
                next_y = entries[idx + 1][1].y0

            # Clip area: start just to the right of the label box, extend to the right margin,
            # and vertically from label baseline to next label
            clip = fitz.Rect(r.x1 + padding_x, max(0, r.y0 - padding_y), page_w, next_y - padding_y)  # type: ignore[name-defined]
            raw = _page_get_text(page, "text", clip=clip) or ""
            raw = _strip_nested_headings(raw)
            raw = _normalize_address(raw)

            key_map = {
                "Shipping To:": "Ship To",
                "Shipping From:": "Shipper",
                "Sold To:": "Sold To",
                "Freight Billing To:": "Freight Billing To",
            }
            key = key_map.get(lab, lab.rstrip(":"))
            if raw and key is not None:
                # prevent grabbing long paragraphs (legal/notes); keep first 3 lines max
                lines = [ln.strip(" ,") for ln in raw.splitlines() if ln.strip()]
                if lines:
                    lines = lines[:3]
                    results[key] = _normalize_address(" ".join(lines))
        return results if results else None
    finally:
        doc.close()


def extract_addresses(text_by_pages: List[PagePayload], pdf_path: Optional[str] = None) -> Dict[str, str]:
    full_text = "\n".join([p.text for p in text_by_pages])
    results: Dict[str, str] = {}

    # 1) Spatial first: the most reliable against interleaving text orders
    if pdf_path:
        spatial = _extract_four_column_addresses_spatial(pdf_path)
        if spatial:
            results.update(spatial)

    # 2) Full-text 4-column heuristic
    if not all(k in results for k in ["Ship To", "Shipper", "Sold To", "Freight Billing To"]):
        four = _extract_four_column_addresses_text(full_text)
        if four:
            for k, v in four.items():
                results.setdefault(k, v)

    # 3) Per-heading fallback
    address_headings = [
        r"Ship\s*To", r"Sold\s*To", r"Bill\s*To", r"Consignee", r"Shipper",
        r"Shipping\s*To", r"Shipping\s*From", r"Freight\s*Billing\s*To"
    ]
    section_cues = [
        r"BOL\s*Number", r"Shipment\s*(?:No\.|Number)", r"Invoice", r"Purchase\s*Order",
        r"Route", r"Terms?", r"UN\s*Number", r"Hazard", r"Product", r"Temperature",
        r"Delivery\s*Number", r"Stage", r"Truck\s*ID", r"Rail\s*Car\s*ID", r"Container\s*ID",
        r"CHEMTREC", r"chemical\s+emergency", r"Received\s+in\s+good\s+order", r"Delivery\s+Receipt",
        r"waives\s+any\s+other\s+collection\s+rights", r"including\s+any\s+right\s+to\s+seek",
    ]
    cues = address_headings + section_cues

    mapping = [
        (r"Ship\s*To", "Ship To"),
        (r"Sold\s*To", "Sold To"),
        (r"Bill\s*To", "Bill To"),
        (r"Consignee", "Consignee"),
        (r"Shipper", "Shipper"),
        (r"Shipping\s*To", "Ship To"),
        (r"Shipping\s*From", "Shipper"),
        (r"Freight\s*Billing\s*To", "Freight Billing To"),
    ]

    def looks_like_address(s: str) -> bool:
        s_up = s.upper()
        if any(bad in s_up for bad in ["CHEMTREC", "EMERGENCY", "EXPRESSLY WAIVES", "INCLUDING ANY RIGHT TO SEEK"]):
            return False
        if not (re.search(r"\d", s) or "," in s or re.search(r"\b(LLC|INC|COMPANY|CORP|CO\.)\b", s_up)):
            return False
        if re.search(r"\b[A-Z]{2}\b\s*\d{5}(?:-\d{4})?", s_up) or "CANADA" in s_up or "USA" in s_up:
            return True
        if re.search(r"\d+\s+\w+", s):
            return True
        return False

    for h_rgx, key in mapping:
        if results.get(key):
            continue
        blk = _capture_block_after_heading(full_text, h_rgx, cues, max_lines=14)
        if not blk:
            continue
        blk = _strip_nested_headings(blk)
        parts = [p.strip() for p in re.split(r"[|;]\s*|\n+", blk) if p.strip()]
        parts2 = [p for p in parts if looks_like_address(p)]
        val = _normalize_address(" ".join(parts2) if parts2 else blk)
        if val:
            results[key] = val

    # Optional NER enrichment
    if spacy is not None and results:
        try:
            nlp = spacy.load("en_core_web_sm")
            for k, v in list(results.items()):
                doc = nlp(v)
                keep = [ent.text for ent in doc.ents if ent.label_ in {"ORG", "GPE", "LOC"}]
                if keep:
                    enriched = v
                    for piece in keep:
                        if piece not in enriched:
                            enriched += f" {piece}"
                    results[k] = _normalize_address(enriched)
        except Exception:
            pass

    return results


# ------------------ Scalar fields & merge ------------------

def normalize_scalar_fields(raw_texts: List[PagePayload]) -> Dict[str, str]:
    text = "\n".join(p.text for p in raw_texts)

    def grab(pattern: str) -> Optional[str]:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        return m.group(1).strip() if m else None

    out: Dict[str, str] = {}

    patterns = {
        "ShippersBOLNo": r"(?:BOL\s*Number|Shippers?\s*BOL\s*No\.?|Shipment\s*No\.?)[^\S\n]*[:#\-]?\s*([A-Z0-9\-]+)",
        "UNNumber": r"UN\s*Number[^\S\n]*[:#\-]?\s*([A-Z0-9\-]+)",
        "HazardClass": r"Hazard\s*Class[^\S\n]*[:#\-]?\s*([A-Za-z0-9\.\-]+)",
        "Gravity": r"API\s*Gravity[^\S\n]*[:#\-]?\s*([0-9]{1,2}(?:\.[0-9])?)",
        "Temperature": r"(?:Temp(?:erature)?)[^\S\n]*[:#\-]?\s*([0-9]{2,3}\.?[0-9]?)",
        "CarrierName": r"Carrier(?:\s*Name)?[^\S\n]*[:#\-]?\s*([A-Za-z0-9 &\-\.\(\)]+)",
        "SealNumber": r"Seal\s*Number[^\S\n]*[:#\-]?\s*([A-Za-z0-9\-]+)",
        "BatchNumber": r"(?:Batch\s*#|Batch\s*No\.?|Batch\s*Number)[^\S\n]*[:#\-]?\s*([A-Za-z0-9\-]+)",
        "ArrivalDate": r"(?:Arrival|Est\.\s*Arrival|ETA)[^\S\n]*Date[^\S\n]*[:#\-]?\s*([0-9]{2}\/[0-9]{2}\/[0-9]{4})",
        "LoadDate": r"(?:Load|Shipment)[^\S\n]*Date[^\S\n]*[:#\-]?\s*([0-9]{2}\/[0-9]{2}\/[0-9]{4})",
    }

    for k, pat in patterns.items():
        val = grab(pat)
        if val:
            out[k] = val

    return out


def merge_results(
    scalar_fields: Dict[str, str],
    address_blocks: Dict[str, str],
    tables: List[Dict[str, Any]],
) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    result.update(scalar_fields)

    addr_map = {
        "Shipper": "ShipperNameAddress",
        "Consignee": "ConsigneeNameAddress",
        "Bill To": "BillTo",
        "Sold To": "SoldTo",
        "Ship To": "Shipping To",
        "Freight Billing To": "Freight Billing To",
    }
    for k, v in address_blocks.items():
        canon = addr_map.get(k, k)
        result[canon] = v

    result["_tables"] = tables

    # Try to derive ProductDetails (first product-like row)
    prod_keys = {"product", "description", "qty", "net", "gross", "temperature"}
    for t in tables:
        rows = t.get("rows") or []
        if not rows:
            continue
        header = [c.strip().lower() for c in rows[0] if isinstance(c, str)]
        if not header:
            continue
        if any(k in " ".join(header) for k in prod_keys):
            if len(rows) > 1:
                first_data = [c for c in rows[1] if isinstance(c, str)]
                if first_data:
                    result["ProductDetails"] = " | ".join(first_data).strip()
                    break

    return result


# ------------------ Table → field mapper ------------------

def _clean_cell(x: Any) -> str:
    if x is None:
        return ""
    s = str(x)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" :|\t\r\n")

def _extract_fields_from_tables(tables: List[Dict[str, Any]]) -> Dict[str, str]:
    """
    Heuristically maps product-like table columns into canonical response fields.
    Keeps "Product" distinct from "Product Code".
    """
    out: Dict[str, str] = {}

    header_aliases = {
        "qty": "Quantity / Volume",
        "quantity": "Quantity / Volume",
        "qty/vol": "Quantity / Volume",
        "volume": "Quantity / Volume",
        "net": "Net Weight",
        "net wt": "Net Weight",
        "net weight": "Net Weight",
        "gross": "Gross Weight",
        "gross wt": "Gross Weight",
        "gross weight": "Gross Weight",
        "gross volume": "Gross Volume",
        "temperature": "Load Temperature",
        "temp": "Load Temperature",
        "product": "Product",            # <- table column "Product"
        "product code": "Product Code",  # <- labeled product code
        "code": "Product Code",
        "hazmat": "Hazmat ID",
        "hazmat id": "Hazmat ID",
        "batch": "Batch",
        "compartment": "Compartment Number",
        "compartment no": "Compartment Number",
        "compartment number": "Compartment Number",
        "freight class": "Freight Class",
    }

    def normalize_header(h: str) -> str:
        h0 = _clean_cell(h).lower()
        h0 = h0.replace("wt.", "wt").replace("vol.", "volume")
        h1 = re.sub(r"[^a-z0-9 ]+", "", h0)
        for key, canon in header_aliases.items():
            if key in h1:
                return canon
        return _clean_cell(h)

    def classify_value_to_field(canon_key: str, val: str) -> Tuple[str, str]:
        v = _clean_cell(val)
        up = v.upper()

        # If a "Product Code" value looks like a label (e.g., RD99C), route to "Product"
        if canon_key == "Product Code":
            if re.search(r"[A-Z]", up) and not re.fullmatch(r"\d{3,}", up):
                return ("Product", v)

        # volume indicators
        if any(u in up for u in ["UG6", "UGL", "UG", "GAL", "GALLON"]):
            if canon_key == "Gross Volume" or "GROSS" in up:
                return ("Gross Volume", v)
            return ("Quantity / Volume", v)

        # weight indicators
        if any(u in up for u in [" LB", " LBS", "POUND"]):
            if canon_key == "Gross Weight" or "GROSS" in up:
                return ("Gross Weight", v.replace("LBS", "LB"))
            if canon_key == "Net Weight" or "NET" in up:
                return ("Net Weight", v.replace("LBS", "LB"))

        # temperature
        if canon_key == "Load Temperature" or re.search(r"\b(?:[0-9]+(?:\.[0-9]+)?)\s*°?\s*[FC]\b", up):
            # normalize to "85.0 °F"
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*°?\s*([FC])", up)
            if m:
                return ("Load Temperature", f"{m.group(1)} °{m.group(2)}")
            return ("Load Temperature", v)

        return (canon_key, v)

    for t in tables:
        rows = t.get("rows") or []
        if not rows:
            continue

        header_raw = [_clean_cell(c) for c in rows[0]]
        header_norm = [normalize_header(h) for h in header_raw]
        data_rows = rows[1:] if any(h for h in header_norm) else rows

        for r in data_rows:
            cells = [_clean_cell(c) for c in r]
            for idx, cell in enumerate(cells):
                if not cell or idx >= len(header_norm):
                    continue

                canon = header_norm[idx]
                if canon not in (
                    "Quantity / Volume", "Net Weight", "Gross Weight", "Gross Volume",
                    "Load Temperature", "Product", "Product Code", "Hazmat ID",
                    "Batch", "Compartment Number", "Freight Class"
                ):
                    continue

                final_key, final_val = classify_value_to_field(canon, cell)
                if final_val and not out.get(final_key):
                    out[final_key] = final_val

    return out


# ------------------ Product row fallback & extras ------------------

def _fallback_parse_first_product_row(full_text: str) -> Dict[str, str]:
    """
    Parses the compact header + data row block:
    Hazmat ID | Product | Qty/Vol | Net Wt. | Gross Wt.
    """
    out: Dict[str, str] = {}
    m = re.search(
        r"Hazmat\s*ID\s+Product\s+Shipped\s+Qty\.\s*Volume\s+Net\s*Wt\.\s+Gross\s*Wt\.\s*\n+([^\n]+)",
        full_text, flags=re.IGNORECASE
    )
    if not m:
        return out
    row = re.sub(r"\s{2,}", " ", m.group(1).strip())
    toks = row.split()

    if len(toks) >= 2:
        out.setdefault("Hazmat ID", toks[0])
        out.setdefault("Product", toks[1])

    pairs = re.findall(r"([0-9][0-9,]*\.?[0-9]*)\s*(UG6|UGL|GAL|LB|LBS)", row, flags=re.IGNORECASE)
    if pairs:
        vol = f"{pairs[0][0]} {pairs[0][1].upper()}"
        out.setdefault("Quantity / Volume", vol)
        for num, unit in pairs:
            if unit.upper() in ("LB", "LBS"):
                out.setdefault("Net Weight", f"{num} LB")
                break
        for num, unit in reversed(pairs):
            if unit.upper() in ("LB", "LBS"):
                out.setdefault("Gross Weight", f"{num} LB")
                break

    return out


def extract_product_extras(text_by_pages: List[PagePayload]) -> Dict[str, str]:
    out = {}
    full = "\n".join(p.text for p in text_by_pages)

    pairs = {
        "Gross Volume": r"Gross\s*volume\s*:\s*([0-9,]+\.[0-9]+)\s*([A-Za-z]+)",
        "Product Code": r"Product\s*Code\s*:\s*([A-Za-z0-9\-]+)",
        "ERG": r"\bERG\s*:\s*([A-Za-z0-9\-]+)",
        "Batch": r"\bBatch\s*:\s*([A-Za-z0-9\-]+)",
        "STCC": r"\bSTCC\s*:\s*([0-9]+)",
        "API Gravity": r"API\s*Gravity\s*:\s*([0-9]{1,2}(?:\.[0-9])?)\s*API",
        "Compartment Number": r"Compartment\s*Number\s*:\s*([0-9]+)",
        "Freight Class": r"Freight\s*Class\s*:\s*([0-9]+)",
        "Load Temperature": r"Load\s*Temperature\s*:\s*([0-9]{2,3}(?:\.[0-9])?)\s*F",
        "Equipment Description": r"Equipment\s*Description\s*:\s*(.+)",
    }
    for k, pat in pairs.items():
        m = re.search(pat, full, flags=re.IGNORECASE)
        if m:
            if k == "Gross Volume" and m.lastindex and m.lastindex >= 2:
                out[k] = f"{m.group(1)} {m.group(2)}"
            else:
                out[k] = m.group(1).strip()

    m_hz = re.search(r"Hazmat\s*Info\s*:\s*([A-Z0-9,\s\|]+)", full, flags=re.IGNORECASE)
    if m_hz:
        out["Hazmat Info"] = re.sub(r"\s+", "", m_hz.group(1)).replace(",", ", ").replace("||", "||")

    # Ensure numeric Freight Class (avoid picking up the "12 Term-Contract ..." noise)
    if "Freight Class" not in out or not re.fullmatch(r"\d{2,3}", out.get("Freight Class", "")):
        m_fc = re.search(r"Freight\s*Class\s*:\s*(\d{2,3})\b", full, flags=re.IGNORECASE)
        if m_fc:
            out["Freight Class"] = m_fc.group(1)

    return out


# ------------------ Post-normalize ------------------

def post_normalize_bol(d: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(d)

    # Variant names → canonical
    if not out.get("ShippersBOLNo") and out.get("BOL Number"):
        out["ShippersBOLNo"] = out.get("BOL Number")

    if not out.get("BatchNumber"):
        out["BatchNumber"] = out.get("Batch") or out.get("Batch #") or out.get("Batch No") or ""

    if not out.get("FreightTerm") and out.get("Shipping Terms"):
        out["FreightTerm"] = out.get("Shipping Terms")

    if not out.get("CarrierName") and out.get("Carrier"):
        out["CarrierName"] = out.get("Carrier")

    # API Gravity → Gravity (numeric)
    if not out.get("Gravity"):
        api_val = out.get("API Gravity") or ""
        m = re.search(r"([0-9]{1,2}(?:\.[0-9])?)", api_val)
        if m:
            out["Gravity"] = m.group(1)

    # BillTo from "Freight Billing To"
    if not out.get("BillTo") and out.get("Freight Billing To"):
        out["BillTo"] = out.get("Freight Billing To")

    # Clean addresses
    for k in [
        "Ship To", "Shipping To", "Sold To", "Bill To", "BillTo",
        "Consignee", "ConsigneeNameAddress", "Shipper", "ShipperNameAddress",
        "Shipping From", "Freight Billing To",
    ]:
        if out.get(k):
            out[k] = _normalize_address(_strip_nested_headings(str(out[k])))

    # Parse ProductDetails for gallons/temperature if present
    pd = out.get("ProductDetails") or ""
    if isinstance(pd, str) and pd:
        nums = re.findall(r"([0-9][0-9,]*\.[0-9]+)", pd)
        if nums and "G" in pd.upper():
            if not out.get("NetGallons") and len(nums) >= 1:
                out["NetGallons"] = nums[0].replace(",", "")
            if not out.get("GrossGallons") and len(nums) >= 2:
                out["GrossGallons"] = nums[1].replace(",", "")
        t = re.search(r"([0-9]{2,3}(?:\.[0-9])?)\s*F\b", pd, re.IGNORECASE)
        if t and not out.get("Temperature"):
            out["Temperature"] = t.group(1)

    return out


# ------------------ Order / Transport ------------------

def extract_company_header(text_by_pages: List[PagePayload]) -> Dict[str, str]:
    header = {"Company (Shipper)": "", "Phone": "", "Fax": "", "Document Type": ""}

    full = "\n".join(p.text for p in text_by_pages)

    m_comp = re.search(
        r"(?P<co>Montana\s+Renewables,\s*LLC)\s*\n(?P<addr>.*?Great\s+Falls\s+MT\s+59404-1955)",
        full, flags=re.IGNORECASE | re.DOTALL
    )
    if m_comp:
        addr_clean = re.sub(r"\s+", " ", m_comp.group('addr')).strip()
        comp_line = f"{m_comp.group('co')}, {addr_clean}"
        header["Company (Shipper)"] = _clean_spaces(comp_line)

    m_pf = re.search(r"Phone:\s*([0-9\-\(\)\s\+]+)\s+Fax:\s*([0-9\-\(\)\s\+]+)", full, flags=re.IGNORECASE)
    if m_pf:
        header["Phone"] = m_pf.group(1).strip()
        header["Fax"] = m_pf.group(2).strip()

    if re.search(r"Straight\s+Bill\s+of\s+Lading\s+\(Not\s+Negotiable\)", full, flags=re.IGNORECASE):
        header["Document Type"] = "Straight Bill of Lading (Not Negotiable)"

    if not header["Fax"]:
        m_fax = re.search(r"\bFax[:\s]*([0-9\-\(\)\s\+]{7,})", full, flags=re.IGNORECASE)
        if m_fax:
            header["Fax"] = m_fax.group(1).strip()

    return header


def extract_order_details(text_by_pages: List[PagePayload]) -> Dict[str, str]:
    out = {}
    full = "\n".join(p.text for p in text_by_pages)

    m_po_line = re.search(r"PO\s*Number\s*:\s*(.+)", full, flags=re.IGNORECASE)
    if m_po_line:
        po_first = m_po_line.group(1).strip()
        post = full[m_po_line.end():].splitlines()
        nxt = ""
        for ln in post:
            if ln.strip():
                nxt = ln.strip()
                break
        po_val = (po_first + " " + nxt).strip() if nxt and len(nxt) <= 8 else po_first
        out["PO Number"] = _clean_spaces(po_val)

    pairs = {
        "Order Number": r"Order\s*Number\s*:\s*([A-Z0-9\-]+)",
        "BOL Number": r"BOL\s*Number\s*:\s*([A-Z0-9\-]+)",
        "Shipment No.": r"Shipment\s*No\.?\s*:\s*([A-Z0-9\-]+)",
        "Estimated Arrival Date": r"(?:Est\.\s*Arrival\s*Date)\s*:\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
        "Shipment Date": r"Shipment\s*Date\s*:\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
        "Carrier": r"Carrier\s*:\s*([A-Z0-9 \-]+COMPANY|[A-Z0-9 \-]+)",
        "Shipping Terms": r"Shipping\s*Terms\s*:\s*([A-Z0-9 \-]+)",
        "Route": r"Route\s*:\s*(.+)",
    }
    for key, pat in pairs.items():
        m = re.search(pat, full, flags=re.IGNORECASE)
        if m:
            out[key] = _clean_spaces(m.group(1))

    return out


def extract_delivery_transport(text_by_pages: List[PagePayload]) -> Dict[str, str]:
    out = {
        "Delivery Number": "",
        "Stage": "",
        "Truck ID": "",
        "Container ID": "",
        "Rail Car ID": "",
        "Seal Numbers": "",
    }
    full = "\n".join(p.text for p in text_by_pages)

    m_del = re.search(r"Delivery\s*Number\s*\n+([A-Z0-9]+)", full, flags=re.IGNORECASE)
    if m_del:
        out["Delivery Number"] = m_del.group(1).strip()

    m_hdr = re.search(
        r"Stage\s+Truck\s*ID\s+Container\s*ID\s+Rail\s*Car\s*ID\s+Seal\s*Number",
        full, flags=re.IGNORECASE
    )
    if not m_hdr:
        return out

    post = full[m_hdr.end():].splitlines()
    line_re = re.compile(
        r"^\s*(?P<stage>\d{3,4})\s+(?P<truck>[A-Z]{1,}\w{4,})\s+(?P<cont>\d{3,})\s+(?P<rail>\d{1,})\s+(?P<seals>(?:\d{1,}\s+)+\d{1,})\s*$",
        re.IGNORECASE
    )

    for ln in post:
        s = ln.strip()
        if not s:
            continue
        m = line_re.match(s)
        if not m:
            if re.search(r"CHEMTREC|EMERGENCY|HELP|CHEMICAL", s, re.IGNORECASE):
                continue
            continue

        out["Stage"] = m.group("stage")
        out["Truck ID"] = m.group("truck")
        out["Container ID"] = m.group("cont")
        out["Rail Car ID"] = m.group("rail")
        seals = [x for x in m.group("seals").split() if x.isdigit()]
        out["Seal Numbers"] = ", ".join(seals)
        break

    return out


# ------------------ Orchestrator ------------------

def extract_bol_multiframe(pdf_path: str) -> Dict[str, Any]:
    pages = read_all_pages_text(pdf_path, do_ocr_fallback=True)
    tables = extract_tables_all_pages(pdf_path)

    scalars = normalize_scalar_fields(pages)
    addresses = extract_addresses(pages, pdf_path=pdf_path)

    merged = merge_results(scalars, addresses, tables)

    # Fallback parse for compact first product row
    fallback_prod = _fallback_parse_first_product_row("\n".join(p.text for p in pages))
    for k, v in fallback_prod.items():
        if v and not merged.get(k):
            merged[k] = v

    # Parse tables into precise response fields
    table_fields = _extract_fields_from_tables(tables)
    for k, v in table_fields.items():
        if not v:
            continue
        if k == "Product Code":
            # do not overwrite numeric "Product Code" with an alpha label; keep distinct from "Product"
            if re.search(r"[A-Za-z]", v) and merged.get("Product Code", ""):
                continue
        if not merged.get(k) or len(v) > len(str(merged.get(k))):
            merged[k] = v

    # Enrich with header, order, delivery/transport, and product extras
    header = extract_company_header(pages)
    order  = extract_order_details(pages)
    transp = extract_delivery_transport(pages)
    pextra = extract_product_extras(pages)

    for block in (header, order, transp, pextra):
        for k, v in block.items():
            if v and not merged.get(k):
                merged[k] = v

    merged = post_normalize_bol(merged)

    # Final address retry per page if still missing critical ones
    for key in ["ShipperNameAddress", "ConsigneeNameAddress", "BillTo", "Shipping To", "Freight Billing To"]:
        if not merged.get(key):
            for pg in pages:
                retry_addr = extract_addresses([pg], pdf_path=None)
                if key == "Shipping To":
                    if retry_addr.get("Ship To"):
                        merged["Shipping To"] = retry_addr["Ship To"]
                        break
                else:
                    raw_k = key.replace("NameAddress", "")
                    if retry_addr.get(raw_k):
                        merged[key] = retry_addr[raw_k]
                        break

    return merged
