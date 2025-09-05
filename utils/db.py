# utils/db.py
# Centralized SQLAlchemy setup + session + models + helpers

import os
from datetime import datetime
from typing import Any, Dict, Iterable, Optional
from contextlib import contextmanager

from sqlalchemy import (
    create_engine, Column, String, Text, DateTime, ForeignKey,
    BigInteger, Float
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import sessionmaker, declarative_base, relationship

# -----------------------------------------------------------------------------
# Connection string
# -----------------------------------------------------------------------------
# Prefer env vars; fall back to your current hardcoded string
# NOTE: If your Postgres service in Docker is named `postgresdb` (compose service),
# leave host as postgresdb. If it’s `postgres`, change accordingly.
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "p4673etrmd")
DB_HOST = os.getenv("DB_HOST", "postgresdb")  # or "postgres"
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "postgres")

# psycopg2 (sync) driver
POSTGRES_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# -----------------------------------------------------------------------------
# Engine & Session
# -----------------------------------------------------------------------------
# pool_pre_ping avoids stale connections; echo=False keeps logs quiet
engine = create_engine(
    POSTGRES_URL,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

Base = declarative_base()

@contextmanager
def get_db():
    """Context-managed session (works in FastAPI deps via yield)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

# -----------------------------------------------------------------------------
# Models (5 tables)
# -----------------------------------------------------------------------------
class Run(Base):
    __tablename__ = "runs"

    run_id = Column(UUID(as_uuid=False), primary_key=True)  # store uuid as text
    filename = Column(Text, nullable=False)
    template = Column(Text, nullable=True)
    quality_score = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    extraction_rows = relationship("ExtractionResult", back_populates="run", cascade="all, delete-orphan")
    validation_rows = relationship("ValidationResult", back_populates="run", cascade="all, delete-orphan")
    autocorrection_rows = relationship("AutocorrectionResult", back_populates="run", cascade="all, delete-orphan")
    snapshots = relationship("PipelineSnapshot", back_populates="run", cascade="all, delete-orphan")


class ExtractionResult(Base):
    __tablename__ = "extraction_results"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    field_name = Column(Text, nullable=False)
    extracted_value = Column(Text, nullable=True)

    run = relationship("Run", back_populates="extraction_rows")


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    field_name = Column(Text, nullable=True)
    extracted_value = Column(Text, nullable=True)
    expected_value = Column(Text, nullable=True)
    validation_status = Column(String(16), nullable=True)  # pass|fail|warn|...
    details = Column(JSONB, nullable=True)

    run = relationship("Run", back_populates="validation_rows")


class AutocorrectionResult(Base):
    __tablename__ = "autocorrection_results"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    field_name = Column(Text, nullable=True)
    original_value = Column(Text, nullable=True)
    corrected_value = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)
    note = Column(Text, nullable=True)

    run = relationship("Run", back_populates="autocorrection_rows")


class PipelineSnapshot(Base):
    __tablename__ = "pipeline_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    payload = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    run = relationship("Run", back_populates="snapshots")


# -----------------------------------------------------------------------------
# Schema management
# -----------------------------------------------------------------------------
def init_db():
    """Create all tables if they don't exist."""
    Base.metadata.create_all(bind=engine)


# -----------------------------------------------------------------------------
# Convenience helpers to persist one full pipeline run
# -----------------------------------------------------------------------------
from uuid import uuid4

def persist_pipeline_run(
    db,
    *,
    filename: str,
    template: Optional[str],
    quality_score: Optional[str],
    extraction_map: Dict[str, Any],
    validation_any: Any,      # list of dicts (your validate_bol) OR dict with mismatches
    autocorrect_any: Any,     # dict {field:{before,after,confidence,note}} OR list
    snapshot_payload: Dict[str, Any],
) -> str:
    run_id = str(uuid4())

    db.add(Run(
        run_id=run_id,
        filename=filename,
        template=template or "",
        quality_score=quality_score or "",
    ))

    # extraction rows
    for field, value in (extraction_map or {}).items():
        db.add(ExtractionResult(
            run_id=run_id,
            field_name=field,
            extracted_value="" if value is None else str(value),
        ))

    # validation rows
    if isinstance(validation_any, list):
        for row in validation_any:
            db.add(ValidationResult(
                run_id=run_id,
                field_name=str(row.get("field", "")),
                extracted_value=None,
                expected_value=None,
                validation_status=str(row.get("status", "")),
                details=row,  # JSONB
            ))
    elif isinstance(validation_any, dict):
        mismatches = validation_any.get("mismatches", [])
        if isinstance(mismatches, list) and mismatches:
            for m in mismatches:
                db.add(ValidationResult(
                    run_id=run_id,
                    field_name=str(m.get("field", "")),
                    extracted_value=str(m.get("extracted_value", "")),
                    expected_value=str(m.get("expected_value", "")),
                    validation_status="Fail",
                    details=m,
                ))
        else:
            db.add(ValidationResult(
                run_id=run_id,
                field_name="",
                extracted_value=None,
                expected_value=None,
                validation_status="",
                details=validation_any,
            ))

    # autocorrection rows
    if isinstance(autocorrect_any, dict):
        for fld, info in autocorrect_any.items():
            info = info or {}
            db.add(AutocorrectionResult(
                run_id=run_id,
                field_name=fld,
                original_value=str(info.get("before", "")),
                corrected_value=str(info.get("after", "")),
                confidence=float(info.get("confidence", 0) or 0.0),
                note=str(info.get("note", "")),
            ))
    elif isinstance(autocorrect_any, list):
        for item in autocorrect_any:
            if not isinstance(item, dict):
                continue
            fld = ""
            orig = ""
            corr = ""
            conf = 0.0
            note = ""
            if "before" in item or "after" in item:
                orig = str(item.get("before", ""))
                corr = str(item.get("after", ""))
                conf = float(item.get("confidence", 0) or 0.0)
                note = str(item.get("note", ""))
            fnc = item.get("field_name_correction", {})
            fvc = item.get("field_value_correction", {})
            if fnc or fvc:
                fld = str(fnc.get("original", fld))
                orig = str(fvc.get("original", orig))
                corr = str(fvc.get("corrected", corr or orig))
                conf = float(fvc.get("confidence", conf) or 0.0)
                note = str(fvc.get("note", note))

            db.add(AutocorrectionResult(
                run_id=run_id,
                field_name=fld,
                original_value=orig,
                corrected_value=corr,
                confidence=conf,
                note=note,
            ))

    # snapshot
    db.add(PipelineSnapshot(run_id=run_id, payload=snapshot_payload))
    return run_id
