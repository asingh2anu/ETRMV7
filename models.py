# models.py
from pydantic import BaseModel
from typing import List, Dict, Any

class PDFRequest(BaseModel):
    pdf_base64: str
    fields: List[str]

class ExtractionResponse(BaseModel):
    template: str
    selected_fields: List[str]
    extraction_results: Dict[str, Any]
    confidence_score: float
