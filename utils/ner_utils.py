import spacy
from typing import List, Dict, Tuple

# Load English spaCy model
try:
    NLP = spacy.load("en_core_web_sm")
except:
    import os
    os.system("python -m spacy download en_core_web_sm")
    NLP = spacy.load("en_core_web_sm")


def extract_with_ner(text: str, custom_labels: List[str]) -> Dict[str, str]:
    """
    Extract named entities from text that match custom field labels.
    """
    doc = NLP(text)
    results = {}

    for ent in doc.ents:
        label = ent.label_.lower()
        value = ent.text.strip()
        for custom_field in custom_labels:
            if label in custom_field.lower() or custom_field.lower() in label:
                if custom_field not in results:
                    results[custom_field] = value
    return results


def extract_named_entities(text: str) -> List[Tuple[str, str]]:
    """
    Returns list of (entity_text, entity_label)
    """
    doc = NLP(text)
    return [(ent.text, ent.label_) for ent in doc.ents]
