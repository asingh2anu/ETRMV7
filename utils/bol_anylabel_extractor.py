# ETRMV5/utils/bol_anylabel_extractor.py
from __future__ import annotations

import io
import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from PIL import Image
import fitz  # PyMuPDF

# ---------- Optional deps ----------
try:
    import pdfplumber  # type: ignore
except Exception:
    pdfplumber = None

try:
    import camelot  # type: ignore
except Exception:
    camelot = None

# ---------- Optional OCR from your project ----------
try:
    from utils.ocr_utils import extract_text_from_images  # type: ignore
except Exception:
    extract_text_from_images = None


# ---------- Pylance-safe wrappers for PyMuPDF ----------
def _page_get_text(page: Any, mode: str = "text", clip: Optional["fitz.Rect"] = None) -> str:
    fn = getattr(page, "get_text", None)
    if fn is None:
        return ""
    if clip is not None:
        try:
            return fn(mode, clip=clip)  # type: ignore[call-arg]
        except TypeError:
            pass
    return fn(mode)  # type: ignore[misc]

def _page_search_for(page: Any, needle: str) -> List["fitz.Rect"]:
    fn = getattr(page, "search_for", None)
    if fn is None:
        return []
    try:
        return fn(needle, quads=False)  # type: ignore[call-arg]
    except TypeError:
        return fn(needle)  # type: ignore[misc]


# ---------- Core types ----------
@dataclass
class PagePayload:
    page_num: int
    text: str


# ---------- Utilities ----------
def _clean_spaces(s: str) -> str:
    return re.sub(r"\s{2,}", " ", (s or "").strip())

def _normalize_addr(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip(" ,"))
    return re.sub(r"[,;]\s*$", "", s)

def _has_meaningful_text(s: str) -> bool:
    return len(_clean_spaces(s)) > 30


# ---------- Read pages (with OCR fallback) ----------
def read_all_pages_text(pdf_path: str, do_ocr_fallback: bool = True) -> List[PagePayload]:
    payloads: List[PagePayload] = []
    doc = fitz.open(pdf_path)
    try:
        for i in range(len(doc)):
            pg = doc.load_page(i)  # type: ignore[attr-defined]
            txt = _page_get_text(pg, "text") or ""
            if do_ocr_fallback and not _has_meaningful_text(txt) and extract_text_from_images:
                pix = pg.get_pixmap(dpi=300)  # type: ignore[attr-defined]
                img_bytes = pix.tobytes("png")
                img = Image.open(io.BytesIO(img_bytes))
                ocr_text = extract_text_from_images([img])
                if _has_meaningful_text(ocr_text):
                    txt = ocr_text
            payloads.append(PagePayload(page_num=i + 1, text=txt))
    finally:
        doc.close()
    return payloads


# ---------- Tables ----------
def extract_tables_all_pages(pdf_path: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []

    if pdfplumber is not None:
        try:
            with pdfplumber.open(pdf_path) as pdf:
                for pnum, page in enumerate(pdf.pages, start=1):
                    try:
                        tables = page.extract_tables() or []
                        for t in tables:
                            out.append({"page_num": pnum, "rows": t})
                    except Exception:
                        continue
        except Exception:
            pass

    if camelot is not None:
        try:
            cam_read = getattr(camelot, "read_pdf", None)
            tabs = cam_read(pdf_path, pages="all", flavor="lattice") if cam_read else []
            for t in tabs or []:
                out.append({"page_num": t.page, "rows": t.data})
        except Exception:
            pass
        try:
            cam_read = getattr(camelot, "read_pdf", None)
            tabs = cam_read(pdf_path, pages="all", flavor="stream") if cam_read else []
            for t in tabs or []:
                out.append({"page_num": t.page, "rows": t.data})
        except Exception:
            pass

    return out


# ---------- RAW key:value from text (preserve labels) ----------
# Label line like: "Order Number: 12345", "Shipping Terms : FCA GREAT FALLS"
_LABEL_LINE = re.compile(r"^\s*(?P<label>(?=[^:]{1,60}:)(?=.*[A-Za-z])[A-Za-z0-9][A-Za-z0-9 \/\.\-&#]{0,59}?)\s*:\s*(?P<value>.*)$", re.IGNORECASE)
_NEXT_LABEL = re.compile(
    r"^\s*[A-Za-z0-9][A-Za-z0-9 \/\.\-&\(\)#]+?\s*:\s*\S+"
)

KEEP_FIRST_VALUE = True          # keep first value for a label
APPEND_PAGE_SUFFIX = True        # suffix later occurrences with __pageN
MAX_VALUE_LINES = 6              # collect up to N lines for multiline values

def extract_kv_pairs_raw(pages: List[PagePayload]) -> "OrderedDict[str, str]":
    kv: "OrderedDict[str, str]" = OrderedDict()
    for p in pages:
        lines = p.text.splitlines()
        i = 0
        while i < len(lines):
            m = _LABEL_LINE.match(lines[i])
            if not m:
                i += 1
                continue

            label = _clean_spaces(m.group("label"))
            val0 = _clean_spaces(m.group("value"))
            collected: List[str] = [val0] if val0 else []
            dangling = (val0 == "")

            # look ahead for wrapped lines until next label or blank
            j = i + 1
            used = 0
            while j < len(lines) and used < MAX_VALUE_LINES:
                nxt = lines[j].rstrip()
                # Heuristic: if previous line had only a label (dangling),
                # treat the immediate next 2 lines as value even if they contain colons
                if dangling and used < 2:
                    collected.append(_clean_spaces(nxt))
                    j += 1
                    used += 1
                    continue
                if not nxt.strip():
                    break
                if (not dangling) and _LABEL_LINE.match(nxt):
                    break
                collected.append(_clean_spaces(nxt))
                j += 1
                used += 1

            value = _clean_spaces(" ".join([c for c in collected if c]))
            if label:
                if label in kv:
                    if APPEND_PAGE_SUFFIX:
                        alt = f"{label}__page{p.page_num}"
                        if alt not in kv:
                            kv[alt] = value
                    elif not KEEP_FIRST_VALUE:
                        kv[label] = value
                else:
                    kv[label] = value

            i = j if used else (i + 1)
    return kv


# ---------- Spatial address clipper (keeps label text as-is) ----------
def extract_four_addresses_spatial(pdf_path: str, labels: List[str] | None = None) -> Dict[str, str]:
    """
    Find label rectangles and clip text to the right/below until the next label,
    returning a dict of {<exact label>: <value>}.
    """
    labels = labels or ["Shipping To:", "Shipping From:", "Sold To:", "Freight Billing To:"]
    out: Dict[str, str] = {}
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return out

    try:
        page = doc.load_page(0)  # type: ignore[attr-defined]
        # find label boxes
        found: Dict[str, fitz.Rect] = {}
        for lab in labels:
            boxes = _page_search_for(page, lab)
            if boxes:
                found[lab] = boxes[0]

        if not found:
            # try same labels without colon
            for lab in [l.rstrip(":") for l in labels]:
                boxes = _page_search_for(page, lab)
                if boxes:
                    found[lab] = boxes[0]

        if not found:
            return out

        entries = [(lab, rect, rect.y0) for lab, rect in found.items()]
        entries.sort(key=lambda x: x[2])

        page_w, page_h = page.rect.width, page.rect.height  # type: ignore[attr-defined]
        pad_x, pad_y = 4, 2

        for idx, (lab, r, _) in enumerate(entries):
            next_y = page_h
            if idx + 1 < len(entries):
                next_y = entries[idx + 1][1].y0

            clip = fitz.Rect(r.x1 + pad_x, max(0, r.y0 - pad_y), page_w, next_y - pad_y)
            raw = _page_get_text(page, "text", clip=clip) or ""
            lines = [ln.strip(" ,") for ln in raw.splitlines() if ln.strip()]
            # keep first 3 lines, remove obvious noise
            keep = []
            for ln in lines[:3]:
                u = ln.upper()
                if any(b in u for b in ["CHEMTREC", "EMERGENCY", "RECEIVED IN GOOD ORDER", "EXPRESSLY WAIVES"]):
                    continue
                keep.append(ln)
            if keep:
                # ensure keys match exactly what was printed (with colon if present)
                key = lab if lab in labels else (lab + ":" if not lab.endswith(":") else lab)
                out[key] = _normalize_addr(" ".join(keep))
    finally:
        doc.close()
    return out


# ---------- Tables → raw structure (headers preserved) ----------
def _clean_cell(x: Any) -> str:
    if x is None:
        return ""
    return _clean_spaces(str(x))

def extract_tables_raw(tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in tables:
        rows = t.get("rows") or []
        if not rows:
            continue
        header = [_clean_cell(c) for c in rows[0]]
        data = [[_clean_cell(c) for c in r] for r in rows[1:]]
        out.append({"page_num": t.get("page_num"), "header": header, "rows": data})
    return out

def flatten_first_product_row_raw(tables_struct: List[Dict[str, Any]]) -> Dict[str, str]:
    """
    Take the first table that looks like product detail and flatten its first row,
    using the header cells EXACTLY as keys.
    """
    hints = {"hazmat", "product", "qty", "volume", "net", "gross", "wt"}
    flat: Dict[str, str] = {}
    for tbl in tables_struct:
        hdr = tbl.get("header", []) or []
        low = [h.lower() for h in hdr]
        if not hdr or not any(any(k in h for k in hints) for h in low):
            continue
        rows = tbl.get("rows") or []
        if not rows:
            continue
        first = rows[0]
        for h, v in zip(hdr, first):
            if h and v and h not in flat:
                flat[h] = v  # preserve original header spelling
        break
    return flat


# ---------- Boosters to match your exact targets ----------
def booster_stage_truck_block(pages: List[PagePayload]) -> Optional[tuple[str, str]]:
    """
    Detect the 'Stage  Truck ID  Container ID  Rail Car ID  Seal Number' header,
    and capture the very next non-empty line as a single combined field.
    Returns ("Stage/Truck/Container/Rail/Seal", "<the row>") or None.
    """
    pat = re.compile(
        r"Stage\s+Truck\s*ID\s+Container\s*ID\s+Rail\s*Car\s*ID\s+Seal\s*Number\s*\n+([^\n]+)",
        re.IGNORECASE
    )
    for p in pages:
        m = pat.search(p.text)
        if m:
            row = _clean_spaces(m.group(1))
            key = "Stage/Truck/Container/Rail/Seal"
            return key, row
    return None

def booster_total_weight_line(pages: List[PagePayload]) -> Optional[tuple[str, str]]:
    """
    Capture 'Total Weight of the Products: <row or values>' if present (same line or next line).
    """
    pat_same = re.compile(r"Total\s+Weight\s+of\s+the\s+Products\s*:\s*([^\n]+)", re.IGNORECASE)
    pat_next = re.compile(r"Total\s+Weight\s+of\s+the\s+Products\s*:\s*\n+([^\n]+)", re.IGNORECASE)
    for p in pages:
        m = pat_same.search(p.text)
        if m:
            return "Total Weight of the Products", _clean_spaces(m.group(1))
        m = pat_next.search(p.text)
        if m:
            return "Total Weight of the Products", _clean_spaces(m.group(1))
    return None


# ---------- RAW builder ----------
def build_output_raw(
    pdf_path: str,
    pages: List[PagePayload],
    tables: List[Dict[str, Any]],
    include_tables: bool = True,
    include_flat_first_row: bool = True,
) -> Dict[str, Any]:
    # 1) Key/Value from text
    kv = extract_kv_pairs_raw(pages)

    # 2) Spatial addresses (don’t override existing, only fill gaps)
    spatial_addr = extract_four_addresses_spatial(
        pdf_path,
        labels=["Shipping To:", "Shipping From:", "Sold To:", "Freight Billing To:"]
    )
    for k, v in spatial_addr.items():
        if k not in kv or not kv[k]:
            kv[k] = v

    # 3) Tables
    tables_struct = extract_tables_raw(tables) if include_tables else []

    # 4) Optional: flatten first product row into raw keys (headers as-is)
    if include_flat_first_row:
        flat = flatten_first_product_row_raw(tables_struct)
        for k, v in flat.items():
            if k not in kv:
                kv[k] = v

    # 5) Boosters for special “combined” fields you asked for
    b1 = booster_stage_truck_block(pages)
    if b1:
        k, v = b1
        if k not in kv:
            kv[k] = v
    b2 = booster_total_weight_line(pages)
    if b2:
        k, v = b2
        if k not in kv:
            kv[k] = v

    selected_fields = list(kv.keys())                 # preserve exact order
    extraction_results = {k: kv.get(k, "") for k in selected_fields}

    out = {
        "selected_fields": selected_fields,
        "extraction_results": extraction_results,
    }
    if include_tables:
        out["_tables_raw"] = tables_struct
    return out


# ---------- Optional: your normalized sidecar ----------
try:
    from utils.bol_multiframe_patch import extract_bol_multiframe  # type: ignore
except Exception:
    extract_bol_multiframe = None  # optional


# ---------- Public entry point ----------
def extract_bol_anylabel(pdf_path: str, return_normalized: bool = False) -> Dict[str, Any]:
    """
    RAW extractor: returns the PDF's own labels and values (no renaming).
    If return_normalized=True and your canonical extractor is available,
    adds a _normalized sidecar without touching RAW keys.
    """
    pages = read_all_pages_text(pdf_path, do_ocr_fallback=True)
    tables = extract_tables_all_pages(pdf_path)

    raw = build_output_raw(pdf_path, pages, tables, include_tables=True, include_flat_first_row=True)

    if return_normalized and extract_bol_multiframe is not None:
        try:
            normalized = extract_bol_multiframe(pdf_path)
            raw["_normalized"] = normalized
        except Exception:
            pass

    return raw
