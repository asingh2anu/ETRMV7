import os
import fitz  # PyMuPDF
from pdf2image import convert_from_path
import numpy as np
import cv2
from typing import Dict, List, Tuple, Optional, Any
from config.fields import TEMPLATE_FIELDS  # Your template field mappings

# ✅ New imports for ML fallback
import logging
from sentence_transformers import SentenceTransformer, util
import torch

try:
    from transformers import LayoutLMv3ForSequenceClassification, LayoutLMv3Processor
except ImportError:
    LayoutLMv3ForSequenceClassification = None
    LayoutLMv3Processor = None


# ------------------------------
# SBERT fallback classifier
# ------------------------------
class SBERTTemplateClassifier:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)
        self.templates: Dict[str, List[str]] = {
            "BOL": ["bill of lading", "shipping manifest", "cargo receipt"],
            "Terminal": [
                "terminal", "vessel", "berth", "jetty", "laytime", "demurrage",
                "nor", "eta", "rotation", "discharge", "loading", "manifest",
                "parcel", "cargo report", "shift", "ullage", "rob"
            ],
        }
        self.template_embeddings = {
            name: [self.model.encode(text, convert_to_tensor=True) for text in texts]
            for name, texts in self.templates.items()
        }

    def classify(self, text: str) -> str:
        """Classify template based on semantic similarity with SBERT embeddings."""
        query_emb = self.model.encode(text, convert_to_tensor=True)
        scores: Dict[str, float] = {}
        for template, embeddings in self.template_embeddings.items():
            max_score = max(float(util.pytorch_cos_sim(query_emb, emb)) for emb in embeddings)
            scores[template] = max_score
        return max(scores.items(), key=lambda x: x[1])[0]


# ------------------------------
# LayoutLMv3 fallback classifier (optional)
# ------------------------------
class LayoutLMTemplateClassifier:
    def __init__(self, model_path: str = "models/layoutlm_template"):
        if LayoutLMv3ForSequenceClassification is None or LayoutLMv3Processor is None:
            raise ImportError("Transformers with LayoutLMv3 not installed.")
        
        # Load processor (sometimes returns a tuple in older versions of HuggingFace)
        processor = LayoutLMv3Processor.from_pretrained(model_path)
        if isinstance(processor, tuple):
            processor = processor[0]
        self.processor = processor

        # Load model
        self.model = LayoutLMv3ForSequenceClassification.from_pretrained(model_path)

    def classify(self, pdf_path: str) -> str:
        """Classify template using LayoutLMv3 (text + layout)."""
        doc = fitz.open(pdf_path)
        page = doc[0]
        text = page.get_text("text") or ""  # type: ignore
        words = page.get_text("words") or []  # type: ignore

        # Render the page image (PyMuPDF >=1.18 has get_pixmap, older had getPixmap)
        # Safe access for PyMuPDF versions
        pix_method = getattr(page, "get_pixmap", None) or getattr(page, "getPixmap", None)
        if pix_method is None:
            raise AttributeError("Neither get_pixmap nor getPixmap found on Page object.")
        pix = pix_method()


        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
        else:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        doc.close()

        # Convert to PIL image for LayoutLMv3
        from PIL import Image
        pil_img = Image.fromarray(img)

        # Prepare encoding
        encoding = self.processor(
            images=pil_img,
            text=text,
            boxes=[[int(w[0]), int(w[1]), int(w[2]), int(w[3])] for w in words],
            return_tensors="pt",
            truncation=True,
            padding="max_length",
            max_length=512
        )

        # Forward pass
        outputs = self.model(**encoding)
        predicted_class = torch.argmax(outputs.logits, dim=1).item()

        # Map class ID → template label
        return "BOL" if predicted_class == 0 else "Terminal"


# ------------------------------
# Template Agent (extended with ML fallback)
# ------------------------------
class TemplateAgent:
    def __init__(self):
        self.templates: Dict[str, List[str]] = {
            "BOL": [
                "Bill", "Lading", "Origin", "Destination",
                "Consignee", "Shipper", "Carrier", "BOL", "Bill of Lading"
            ],
            "Terminal": [
                "Terminal", "Vessel", "Berth", "Jetty", "Laytime", "Demurrage",
                "NOR", "ETA", "Rotation", "Discharge", "Loading", "Manifest",
                "Parcel", "Cargo Report", "Shift", "Ullage", "ROB"
            ],
        }

        self.manual_overrides: Dict[str, Dict[str, Any]] = {
            "124297-Shipping+reports+with+Components.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124311-NOX_0613-1525.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124323-20250614_Rt+Hon+Paul+J+Martin_10974080.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124326-20250614_FURE+VITEN_10923777.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124334-Jun+12_8129.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124368-Jun+13_5927-2.pdf": {"template": "Terminal", "quality_score": 50.0},
            "124373-Jun+12_5921-2.pdf": {"template": "Terminal", "quality_score": 50.0},
        }

        self.confidence_threshold: float = 0.35
        self.min_hits_for_confidence: int = 3

    def detect_template(self, pdf_path: str, use_ml_fallback: bool = True) -> Dict[str, Any]:
        """Detect template (BOL / Terminal) with keywords + optional ML fallback."""
        if not pdf_path or not os.path.exists(pdf_path):
            return {"template": None, "error": f"PDF not found at {pdf_path}"}

        file_name = os.path.basename(pdf_path)
        if file_name in self.manual_overrides:
            forced = self.manual_overrides[file_name]
            tpl, q = forced["template"], forced["quality_score"]
            return {
                "template": tpl,
                "quality_score": q,
                "low_quality": q is not None and q < 50,
                "available_fields": TEMPLATE_FIELDS.get(tpl, {}),
                "confidence": 1.0,
                "detected_templates": {tpl: 1.0},
                "rca": "Manual override applied.",
                "error": None,
            }

        try:
            text = self.extract_text(pdf_path)
        except Exception as e:
            return {
                "template": "BOL",
                "quality_score": None,
                "low_quality": False,
                "available_fields": TEMPLATE_FIELDS.get("BOL", {}),
                "confidence": 0.0,
                "detected_templates": {},
                "rca": f"Failed to extract text; defaulted to BOL. Error: {str(e)}",
                "error": str(e),
            }

        # Keyword scores
        scores, hits = self._score_templates(text)
        best_tpl, best_score = self._choose(scores)

        try:
            quality_score = self.calculate_quality_score(pdf_path)
        except Exception:
            quality_score = None
        low_quality = quality_score is not None and quality_score < 50

        # ----------------------
        # Decision logic
        # ----------------------
        final_tpl, final_conf, rca = best_tpl, round(best_score, 3), None
        if best_score < self.confidence_threshold or sum(hits.get(best_tpl, [])) < self.min_hits_for_confidence:
            if use_ml_fallback:
                try:
                    # ✅ Explicit LayoutLM usage
                    if LayoutLMv3ForSequenceClassification is not None:
                        classifier = LayoutLMTemplateClassifier(model_path="models/layoutlm_template")
                        final_tpl = classifier.classify(pdf_path)
                        rca = f"LayoutLM fallback used via model at models/layoutlm_template. Scores: {scores}"
                    else:
                        classifier = SBERTTemplateClassifier()
                        final_tpl = classifier.classify(text)
                        rca = f"SBERT fallback used. Scores: {scores}"
                    final_conf = 0.9
                except Exception as e:
                    logging.error(f"ML fallback failed: {e}")
                    final_tpl, final_conf = "BOL", 0.0
                    rca = f"Fallback failed, defaulted to BOL. {e}"
            else:
                final_tpl, final_conf = "BOL", 0.0
                rca = f"Low keyword confidence; defaulted to BOL. Scores: {scores}"
        else:
            if final_tpl != "BOL":
                top_terms = self._format_top_terms(hits.get(final_tpl, []), self.templates[final_tpl])
                rca = f"Template Mismatch: Detected {final_tpl} based on {top_terms}. Scores: {scores}"

        return {
            "template": final_tpl,
            "quality_score": quality_score,
            "low_quality": low_quality,
            "available_fields": TEMPLATE_FIELDS.get(final_tpl, {}),
            "confidence": final_conf,
            "detected_templates": scores,
            "rca": rca,
            "error": None,
        }

    # -------------------------
    # Helpers
    # -------------------------
    def extract_text(self, pdf_path: str) -> str:
        doc = fitz.open(pdf_path)
        text = "".join(page.get_text("text") or "" for page in doc)  # type: ignore
        doc.close()
        return text

    def calculate_quality_score(self, pdf_path: str) -> float:
        try:
            doc = fitz.open(pdf_path)
            text_length = sum(len(page.get_text("text") or "") for page in doc)  # type: ignore
            doc.close()
            if text_length > 50:
                return 100.0

            POPPLER_PATH = r"C:\poppler-24.07.0\Library\bin"
            images = convert_from_path(pdf_path, poppler_path=POPPLER_PATH)
            scores = []
            for img in images:
                img_gray = cv2.equalizeHist(np.array(img.convert("L")))
                laplacian_var = cv2.Laplacian(img_gray, cv2.CV_64F).var()
                scores.append(min(max(laplacian_var / 100.0, 0), 100))
            return round(float(np.mean(scores)), 2)
        except Exception as e:
            logging.error(f"Quality score calculation failed: {e}")
            return 0.0

    def _score_templates(self, text: str) -> Tuple[Dict[str, float], Dict[str, List[int]]]:
        text_l = text.lower()
        scores: Dict[str, float] = {}
        hits: Dict[str, List[int]] = {}
        for tpl, keywords in self.templates.items():
            tpl_hits = [text_l.count(kw.lower()) for kw in keywords]
            hits[tpl] = tpl_hits
            scores[tpl] = round(sum(1 for c in tpl_hits if c > 0) / (len(keywords) or 1), 3)
        return scores, hits

    def _choose(self, scores: Dict[str, float]) -> Tuple[str, float]:
        if not scores:
            return "BOL", 0.0
        best_tpl = max(scores, key=lambda k: scores[k])
        return best_tpl, scores.get(best_tpl, 0.0)

    def _format_top_terms(self, counts: List[int], keywords: List[str], top_k: int = 5) -> List[str]:
        pairs = [(kw, cnt) for kw, cnt in zip(keywords, counts)]
        pairs.sort(key=lambda x: x[1], reverse=True)
        return [kw for kw, cnt in pairs if cnt > 0][:top_k]
