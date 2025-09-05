# utils/validation_io.py
from pathlib import Path
import pandas as pd

def load_validation_table(path: str | Path):
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Validation file not found: {p}")

    ext = p.suffix.lower()
    if ext == ".csv":
        # CSV is text; handle encoding fallbacks
        try:
            return pd.read_csv(p, encoding="utf-8")
        except UnicodeDecodeError:
            return pd.read_csv(p, encoding="latin1")
    elif ext in {".xlsx", ".xls"}:
        return pd.read_excel(p, engine=None)  # auto-pick openpyxl/xlrd
    elif ext == ".xlsb":
        return pd.read_excel(p, engine="pyxlsb")
    else:
        raise ValueError(f"Unsupported validation file type: {ext}")
