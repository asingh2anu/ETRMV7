"""
Adaptive Extraction Agent
-------------------------
This agent uses a fine-tuned spaCy/Transformers NER model
to extract structured fields from PDF text.

✅ Load your trained model from ./models/ner/model-best
✅ Returns entity → value mapping
✅ Can be combined with Regex/SBERT extraction results
"""

import os
from typing import Dict, Any, List
import spacy


# agents/adaptive_extraction_agent.py
import spacy
import os

class AdaptiveExtractionAgent:
    def __init__(self, model_path: str):
        if os.path.exists(model_path):
            try:
                self.nlp = spacy.load(model_path)
                self.enabled = True
                print(f"[INFO] Adaptive NER loaded from {model_path}")
            except Exception as e:
                print(f"[WARN] Failed to load NER model: {e}")
                self.nlp = None
                self.enabled = False
        else:
            print(f"[WARN] NER model not found at {model_path}. Adaptive agent disabled.")
            self.nlp = None
            self.enabled = False

    def extract(self, text: str):
        if not self.enabled or not text or self.nlp is None:
            return {}  # fallback: no NER available
        doc = self.nlp(text)
        results = {}
        for ent in doc.ents:
            results[ent.label_] = ent.text
        return results


# ---------------- Example usage ----------------
if __name__ == "__main__":
    # Load adaptive agent
    agent = AdaptiveExtractionAgent("./models/ner/model-best")

    # Example text (replace with actual PDF extracted text)
    sample_text = """
    Bill of Lading Number: BOL12345
    Carrier: DHL Logistics
    SCAC Code: DHLX
    Vehicle No: MH12AB3456
    Seal No: 998877
    Product: Crude Oil
    UN Number: UN1203
    Hazard Class: 3
    """

    extracted = agent.extract(sample_text)
    print("📑 Adaptive Extraction Results:")
    for field, values in extracted.items():
        print(f" - {field}: {values}")
