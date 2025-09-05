# utils/validators.py
from __future__ import annotations
import re
from typing import Any, Callable, Dict

# Re-export normalizers
from .normalizers import (
    NORMALIZERS,
    clean_text,
    only_digits,
    num_from_text,
    normalize_date,
)

# -------- format validators (boolean) --------
DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")  # after normalize_date
SCAC_RX = re.compile(r"^[A-Z]{2,4}$")
UN_RX   = re.compile(r"^UN\d{3,4}$", re.I)

def _non_empty(x: Any) -> bool:
    return bool(str(x).strip())

def _is_date(x: Any) -> bool:
    return bool(DATE_RX.match(str(x).strip()))

def _is_digits(x: Any, min_len: int = 1) -> bool:
    return len(only_digits(x or "")) >= min_len

def _is_scac(x: Any) -> bool:
    return bool(SCAC_RX.match(str(x).strip().upper()))

def _is_un(x: Any) -> bool:
    return bool(UN_RX.match(str(x).strip().upper()))

def _is_gallons(x: Any) -> bool:
    n = num_from_text(x)
    return (n is not None) and (n > 0)

def _is_api_gravity(x: Any) -> bool:
    n = num_from_text(x)
    return (n is not None) and (0 <= n <= 100)

# Canonical field -> boolean validator
VALIDATORS: Dict[str, Callable[[Any], bool]] = {
    "ShippersBOLNo": lambda v: _is_digits(v, min_len=6),
    "LoadDate": _is_date,
    "Product": _non_empty,
    "Shipper": _non_empty,
    "Ship To": _non_empty,
    "Origin": _non_empty,
    "Destination": _non_empty,
    "MOT": _non_empty,

    # extras (optional)
    "CarrierSCAC": _is_scac,
    "UNHazmatCode": _is_un,
    "UNNumber": _is_un,
    "NetGallons": _is_gallons,
    "GrossGallons": _is_gallons,
    "Gravity": _is_api_gravity,
    "Temperature": _non_empty,
    "Country": _non_empty,
    "State": _non_empty,
}

__all__ = [
    "VALIDATORS",
    "NORMALIZERS",
    "clean_text",
    "only_digits",
    "num_from_text",
    "normalize_date",
]
