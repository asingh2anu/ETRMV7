import os
import uuid
import tempfile
from datetime import datetime
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional

from agents.extraction_agent import ExtractionAgent
from agents.template_agent import TemplateAgent

# --- ChromaDB logger (minimal) ---
try:
    import chromadb
    from chromadb.config import Settings
    chroma_client = chromadb.PersistentClient(
        path="./chroma_db", settings=Settings(anonymized_telemetry=False)
    )
    step_collection = chroma_client.get_or_create_collection("etrm_steps")
    raw_collection = chroma_client.get_or_create_collection("etrm_raw")
except Exception:
    chroma_client = None
    step_collection = None
    raw_collection = None


def _force_str_dict(d: dict) -> dict:
    """Convert all dict values to string for Chroma metadata."""
    return {str(k): str(v) for k, v in (d or {}).items()}


def log_step(file_id: str, step: str, input_meta: dict,
             output: dict, raw_text: Optional[str] = None):
    if not step_collection:
        return
    try:
        doc_id = f"{step}_{str(file_id)}_{uuid.uuid4().hex}"
        step_collection.add(
            ids=[doc_id],
            documents=[str(output)[:4000]],
            metadatas=_force_str_dict({**input_meta,
                                       "step": step,
                                       "ts": datetime.utcnow().isoformat()})
        )
        if raw_text and raw_collection:
            raw_collection.add(
                ids=[f"raw_{str(file_id)}"],
                documents=[raw_text],
                metadatas={"file": str(input_meta.get("pdf")),
                           "ts": datetime.utcnow().isoformat()}
            )
    except Exception as e:
        print("Chroma log_step error:", e)


# --- FastAPI Router ---
router = APIRouter(prefix="", tags=["BOL Extraction"])

# Use UUID to avoid float IDs
extraction_agent = ExtractionAgent(excel_path="ETRM VALIDATION.xlsx")
template_agent = TemplateAgent()
