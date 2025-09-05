# agents/validation_agent.py
from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict

import pandas as pd

logger = logging.getLogger(__name__)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_h)
logger.setLevel(logging.INFO)


class ValidationResult(TypedDict, total=False):
    ok: bool
    file: str
    issues: List[str]
    matches: List[Dict[str, Any]]
    status: Dict[str, Any]


class ValidationAgent:
    """
    Loads and serves a ground-truth validation table for your extraction pipeline.
    - Robustly reads .xlsx/.xls/.xlsb/.csv without UTF-8 decode errors.
    - Path via constructor, ENV (VALIDATION_EXCEL_PATH), or default ./data/ETRM VALIDATION.xlsx
    - Does not crash your app on failure; logs a clear warning and keeps `self.df=None`.
    """

    def __init__(
        self,
        path: Optional[str] = None,
        sheet: Optional[str] = None,
        required_cols: Optional[List[str]] = None,
    ) -> None:
        self.path = Path(path or os.getenv("VALIDATION_EXCEL_PATH", "./data/ETRM VALIDATION.xlsx"))
        self.sheet = sheet
        self.required_cols = required_cols or []
        self.df: Optional[pd.DataFrame] = None

        try:
            self.df = self._load_table(self.path, self.sheet)

            missing = [c for c in self.required_cols if c not in self.df.columns]
            if missing:
                logger.warning(
                    "[Startup] ValidationAgent loaded, but missing required columns: %s",
                    ", ".join(missing),
                )

            logger.info(
                "[Startup] ValidationAgent initialized with %d rows and %d columns from %s%s",
                len(self.df),
                self.df.shape[1],
                str(self.path),
                f" (sheet='{self.sheet}')" if self.sheet else "",
            )

        except Exception as e:
            self.df = None
            logger.warning(
                "[Startup] ValidationAgent not initialized yet: %s. "
                "Set VALIDATION_EXCEL_PATH or place Excel under ./data/",
                e,
            )

    # ---------------- Public API ----------------

    @property
    def is_ready(self) -> bool:
        return isinstance(self.df, pd.DataFrame) and not self.df.empty

    def status(self) -> Dict[str, Any]:
        return {
            "ready": self.is_ready,
            "path": str(self.path),
            "sheet": self.sheet,
            "rows": 0 if self.df is None else int(len(self.df)),
            "columns": [] if self.df is None else list(map(str, self.df.columns)),
        }

    def head(self, n: int = 5) -> List[Dict[str, Any]]:
        if not self.is_ready:
            return []
        return self.df.head(n).to_dict(orient="records")  # type: ignore[union-attr]

    def find_by_key(self, key_value: Any, key_column: str) -> List[Dict[str, Any]]:
        """
        Return rows where key_column == key_value.
        Example: find_by_key('INV-123', 'InvoiceNumber')
        """
        if not self.is_ready:
            return []
        if key_column not in self.df.columns:  # type: ignore[union-attr]
            logger.warning("Key column '%s' not found in validation table.", key_column)
            return []
        hits = self.df[self.df[key_column] == key_value]  # type: ignore[index]
        return hits.to_dict(orient="records")  # type: ignore[union-attr]

    def validate_record(self, record: Dict[str, Any], id_column: Optional[str] = None) -> Dict[str, Any]:
        """
        Very light stub you can extend with fuzzy/format/autocorrect logic.
        """
        report: Dict[str, Any] = {"ok": self.is_ready, "issues": [], "matches": []}
        if not self.is_ready:
            report["issues"].append("Validation table not loaded.")
            return report

        # If you have an ID to match on, try direct equality lookup
        if id_column and id_column in record and id_column in self.df.columns:  # type: ignore[union-attr]
            hits = self.df[self.df[id_column] == record[id_column]]  # type: ignore[index]
            report["matches"] = hits.to_dict(orient="records")  # type: ignore[union-attr]
            if getattr(hits, "empty", True):
                report["issues"].append(f"No exact match found for {id_column}={record.get(id_column)!r}.")

        return report

    # ---- Methods expected by main.py (wrappers) ----

    def validate(self, filename: str, extracted: Dict[str, Any]) -> ValidationResult:
        """
        Public API expected by main.py
        - filename: source file being validated
        - extracted: your extracted fields dict
        """
        report = self.validate_record(extracted)
        return ValidationResult(
            ok=bool(report.get("ok")),
            file=str(filename),
            issues=list(report.get("issues", [])),
            matches=list(report.get("matches", [])),
            status=self.status(),
        )

    def run_validation(self, filename: str, extracted: Dict[str, Any]) -> ValidationResult:
        """
        Back-compat alias for validate(); some codebases call run_validation().
        """
        return self.validate(filename, extracted)

    # ---------------- Internals ----------------

    def _load_table(self, path: Path, sheet: Optional[str]) -> pd.DataFrame:
        """
        Robustly load CSV / Excel / Excel Binary without encoding errors.
        - CSV uses UTF-8, then falls back to latin1 if needed.
        - .xlsx/.xls use pandas' excel engines (openpyxl/xlrd).
        - .xlsb uses pyxlsb engine.
        """
        if not path.exists():
            raise FileNotFoundError(f"Validation file not found: {path}")

        ext = path.suffix.lower()
        if ext == ".csv":
            try:
                return pd.read_csv(path, encoding="utf-8")
            except UnicodeDecodeError:
                return pd.read_csv(path, encoding="latin1")

        if ext in {".xlsx", ".xls"}:
            return pd.read_excel(path, sheet_name=sheet if sheet else 0)

        if ext == ".xlsb":
            return pd.read_excel(path, engine="pyxlsb", sheet_name=sheet if sheet else 0)

        raise ValueError(f"Unsupported validation file type: {ext}")


# Optional factory, mirrors other agents
def create_validation_agent(**kwargs: Any) -> ValidationAgent:
    return ValidationAgent(**kwargs)
