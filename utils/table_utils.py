# utils/table_utils.py

import re
import pdfplumber
from typing import Dict, List, Tuple, Optional, Sequence
from utils.patterns import FIELDS, PATTERNS

# ----------------- helpers -----------------

def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()

def _clean(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()

HEADER_TOKENS = {
    "hazmat", "id", "product", "prod", "description", "shipped", "qty", "quantity",
    "volume", "net", "wt", "weight", "gross", "uom", "unit", "no.", "no", "sku", "code"
}

# e.g., RD99C, ABC-123, R-134a
PRODUCT_CODE_LIKE = re.compile(r"\b([A-Z0-9]{3,}[A-Z0-9\-_/]{0,10})\b")

def _looks_like_header(val: str) -> bool:
    v = _norm(val)
    if not v:
        return True
    if v.startswith("hazmat id product"):
        return True
    if ("product" in v or "description" in v) and ("shipped" in v or "qty" in v or "quantity" in v):
        return True
    tokens = [t for t in re.split(r"[^\w]+", v) if t]
    if tokens and sum(t in HEADER_TOKENS for t in tokens) >= max(3, len(tokens) // 2):
        return True
    if len(tokens) <= 2 and any(t in HEADER_TOKENS for t in tokens):
        return True
    return False

def _flatten_table(table: Sequence[Sequence[Optional[str]]]) -> str:
    """Flatten table cells into a single string (for regex scanning)."""
    return "\n".join(" ".join(_clean(c) for c in (row or [])) for row in (table or []))

def _iter_rows(tbl: Sequence[Sequence[Optional[str]]]):
    for r in (tbl or []):
        yield [_clean(c) for c in (r or [])]

def _find_header_row_and_product_col(tbl: Sequence[Sequence[Optional[str]]]) -> Tuple[Optional[int], Optional[int]]:
    """
    Locate the header row and the most likely Product/Description column.
    We scan the first few rows to allow multi-line headers.
    """
    header_row_idx: Optional[int] = None
    prod_col_idx: Optional[int] = None
    for i, row in enumerate(_iter_rows(tbl[:4])):  # scan up to 4 rows
        row_norm = [_norm(c) for c in row]
        if not any(row_norm):
            continue
        headerish_count = sum(any(tok in c for tok in HEADER_TOKENS) for c in row_norm)
        if headerish_count >= 2 or any(_looks_like_header(c) for c in row):
            header_row_idx = i
            best_idx = None
            best_score = -1
            for j, cell in enumerate(row_norm):
                score = 0
                if "product" in cell: score += 3
                if "description" in cell: score += 2
                if "sku" in cell or "code" in cell or "id" in cell: score += 1
                if score > best_score:
                    best_score, best_idx = score, j
            prod_col_idx = best_idx
            break
    return header_row_idx, prod_col_idx

def _first_data_row(tbl: Sequence[Sequence[Optional[str]]], start_idx: int) -> Optional[int]:
    """
    Return the first row index after start_idx that looks like data (not a header/blank).
    """
    for i, row in enumerate(_iter_rows(tbl[start_idx + 1:]), start=start_idx + 1):
        if not any(row):
            continue
        if all(_looks_like_header(c) for c in row if c):
            continue
        return i
    return None

def _row_text(row: Sequence[Optional[str]]) -> str:
    return " ".join(_clean(c) for c in (row or []) if _clean(c))

def _extract_product_candidate_from_row(row: Sequence[Optional[str]], prod_idx: Optional[int]) -> Optional[str]:
    """
    Try the suspected product column; if empty/header-ish, look for a code-like token in the row.
    As a last resort, build a short description from non-numeric cells.
    """
    candidate: Optional[str] = None
    if prod_idx is not None and prod_idx < len(row):
        candidate = _clean(row[prod_idx])
    if not candidate or _looks_like_header(candidate):
        candidate = None

    if candidate is None:
        rt = _row_text(row)
        m = PRODUCT_CODE_LIKE.search(rt)
        if m:
            candidate = m.group(1)

    if candidate:
        candidate = candidate.strip(" .,:;|")
        if _looks_like_header(candidate):
            return None
    return candidate

def _product_from_table(tbl: Sequence[Sequence[Optional[str]]]) -> Optional[str]:
    """
    From a table with a Product/Description column, return the product cell from the first real data row.
    """
    if not tbl or len(tbl) < 2:
        return None

    hdr_idx, prod_idx = _find_header_row_and_product_col(tbl)
    if hdr_idx is None:
        return None

    data_idx = _first_data_row(tbl, hdr_idx)
    if data_idx is None:
        return None

    row = [_clean(c) for c in (tbl[data_idx] or [])]
    candidate = _extract_product_candidate_from_row(row, prod_idx)

    # If first data row is totals/blank, peek ahead a couple rows
    if not candidate:
        for look_ahead in range(1, 3):
            i = data_idx + look_ahead
            if i >= len(tbl):
                break
            r = [_clean(c) for c in (tbl[i] or [])]
            candidate = _extract_product_candidate_from_row(r, prod_idx)
            if candidate:
                break

    # Last resort: short description from non-numeric cells
    if not candidate:
        non_numeric = [c for c in row if not re.fullmatch(r"[0-9.,\-]+", c)]
        if non_numeric:
            candidate = " ".join(non_numeric[:3])

    return candidate or None

# ----------------- main -----------------

def extract_fields_from_tables(pdf_path: str) -> Tuple[Dict[str, str], List[str], str]:
    """
    Extracts invoice fields from tables in a PDF.
    Returns:
        fields_dict: {field_name: extracted_value}
        matched_list: list of matched field names
        error_message: error string if any
    """
    all_text: List[str] = []
    all_tables: List[Sequence[Sequence[Optional[str]]]] = []
    error_message = ""

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables() or []
                for tbl in tables:
                    norm_tbl = [[_clean(c) for c in (row or [])] for row in (tbl or [])]
                    all_tables.append(norm_tbl)
                    all_text.append(_flatten_table(norm_tbl))
    except Exception as e:
        error_message = f"[ERROR] Could not read tables from '{pdf_path}': {e}"
        print(error_message)
        return {f: "N/A" for f in FIELDS}, [], error_message

    joined = "\n".join(all_text)
    out: Dict[str, str] = {f: "N/A" for f in FIELDS}

    # 1) Regex-first pass (defensive to accept compiled or raw strings)
    for field, regex in PATTERNS.items():
        try:
            m = regex.search(joined)
        except Exception:
            rx = re.compile(regex) if isinstance(regex, str) else None
            m = rx.search(joined) if rx else None
        if m:
            group_idx = m.lastindex if m and m.lastindex else 1
            value = (m.group(group_idx) or m.group(0))
            value = _clean(value)
            if value:
                out[field] = value

    # 2) Table-aware correction for Product/ProductName
    out.setdefault("ProductName", "N/A")
    out.setdefault("Product", "N/A")

    needs_fix_pn = (out.get("ProductName") == "N/A") or _looks_like_header(out.get("ProductName", ""))
    needs_fix_p  = (out.get("Product")     == "N/A") or _looks_like_header(out.get("Product", ""))

    if needs_fix_pn or needs_fix_p:
        # Prefer a code-looking regex value if available
        preferred_code = None
        for key in ("ProductName", "Product"):
            rx = PATTERNS.get(key)
            if not rx:
                continue
            try:
                m = rx.search(joined)
            except Exception:
                rx = re.compile(rx) if isinstance(rx, str) else None
                m = rx.search(joined) if rx else None
            if m:
                gi = m.lastindex if (m and m.lastindex) else 1
                preferred_code = _clean(m.group(gi) if gi else m.group(0))
                break

        for tbl in all_tables:
            candidate = _product_from_table(tbl)
            if candidate:
                # Keep a code-like regex match if the table candidate looks descriptive but not code
                if preferred_code and PRODUCT_CODE_LIKE.search(preferred_code) and not PRODUCT_CODE_LIKE.search(candidate):
                    out["ProductName"] = preferred_code
                    out["Product"] = preferred_code
                else:
                    out["ProductName"] = candidate
                    out["Product"] = candidate
                break

    # Final mirror
    if out["ProductName"] == "N/A" and out["Product"] != "N/A":
        out["ProductName"] = out["Product"]
    if out["Product"] == "N/A" and out["ProductName"] != "N/A":
        out["Product"] = out["ProductName"]

    matched = [f for f, v in out.items() if v != "N/A"]
    return out, matched, error_message
