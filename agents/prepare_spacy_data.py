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
            return {}  # ✅ Safe fallback, continue pipeline
        doc = self.nlp(text)
        results = {}
        for ent in doc.ents:
            results[ent.label_] = ent.text
        return results
