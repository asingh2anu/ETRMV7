import os
import fitz  # PyMuPDF
import joblib
import logging
from sentence_transformers import SentenceTransformer, util
import torch

try:
    from transformers import LayoutLMv3ForSequenceClassification, LayoutLMv3Processor
except ImportError:
    LayoutLMv3ForSequenceClassification = None
    LayoutLMv3Processor = None

# ------------------------------
# SBERT Fallback Classifier
# ------------------------------
class SBERTTemplateClassifier:
    def __init__(self, model_name="all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)
        self.templates = {
            "BOL": ["bill of lading", "shipping manifest", "cargo receipt"],
            "Non-BOL": ["invoice", "financial statement", "etrm report"]
        }
        self.template_embeddings = {
            name: [self.model.encode(text, convert_to_tensor=True) for text in texts]
            for name, texts in self.templates.items()
        }

    def classify(self, text: str) -> str:
        query_emb = self.model.encode(text, convert_to_tensor=True)
        scores = {}
        for template, embeddings in self.template_embeddings.items():
            max_score = max(float(util.pytorch_cos_sim(query_emb, emb)) for emb in embeddings)
            scores[template] = max_score
        # Pick the best-scoring template
        return max(scores.items(), key=lambda x: x[1])[0]


# ------------------------------
# LayoutLMv3 Classifier (optional)
# ------------------------------
class LayoutLMTemplateClassifier:
    def __init__(self, model_path="models/layoutlm_template"):
        if LayoutLMv3ForSequenceClassification is None or LayoutLMv3Processor is None:
            raise ImportError("Transformers with LayoutLMv3 not installed.")
        processor_obj = LayoutLMv3Processor.from_pretrained(model_path)
        self.processor = processor_obj[0] if isinstance(processor_obj, tuple) else processor_obj
        self.model = LayoutLMv3ForSequenceClassification.from_pretrained(model_path)

    def classify(self, pdf_path: str) -> str:
        doc = fitz.open(pdf_path)
        page = doc[0]
        text = page.getText("text") #type: ignore
        words = page.getText("words") #type: ignore

        encoding = self.processor(
            images=None, text=text, boxes=[[w[0], w[1], w[2], w[3]] for w in words],
            return_tensors="pt", truncation=True, padding="max_length", max_length=512
        )
        outputs = self.model(**encoding)
        predicted_class = torch.argmax(outputs.logits, dim=1).item()

        return "BOL" if predicted_class == 0 else "Non-BOL"


# ------------------------------
# Unified API
# ------------------------------
from typing import Optional

def classify_template(pdf_text: str, pdf_path: Optional[str] = None, method: str = "auto") -> str:
    """
    Classify a PDF into BOL / Non-BOL using ML methods.
    Priority: LayoutLMv3 (if available) > SBERT > fallback "Unknown"
    """
    try:
        if method in ["auto", "layoutlm"] and LayoutLMv3ForSequenceClassification is not None:
            if pdf_path is not None:
                classifier = LayoutLMTemplateClassifier()
                return classifier.classify(pdf_path)
            else:
                logging.warning("pdf_path is required for LayoutLM classification, falling back to SBERT.")
    except Exception as e:
        logging.warning(f"LayoutLM classification failed, falling back to SBERT: {e}")

    try:
        classifier = SBERTTemplateClassifier()
        return classifier.classify(pdf_text)
    except Exception as e:
        logging.error(f"SBERT classification failed: {e}")
        return "Unknown"
