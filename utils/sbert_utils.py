from sentence_transformers import SentenceTransformer, util
from typing import List, Tuple, Dict

# Load a small, fast SBERT model (can be replaced with any other)
MODEL = SentenceTransformer("all-MiniLM-L6-v2")


def most_similar_field(text: str, field_labels: List[str]) -> Tuple[str, float]:
    """
    Find the most similar field from field_labels to the input text using SBERT similarity.
    """
    # Generate embeddings
    text_embedding = MODEL.encode(text, convert_to_tensor=True)
    label_embeddings = MODEL.encode(field_labels, convert_to_tensor=True)

    # Compute cosine similarity
    similarities = util.pytorch_cos_sim(text_embedding, label_embeddings)  # shape: (1, N)
    similarities = similarities.squeeze(0)  # shape: (N,)

    # Get best match index and score
    best_idx = int(similarities.argmax())
    best_score = float(similarities[best_idx])

    return field_labels[best_idx], best_score


def extract_with_sbert(text: str, field_labels: List[str], threshold: float = 0.6) -> Dict[str, str]:
    """
    Extract likely field-value pairs using SBERT similarity against field labels.
    Returns a dict of {field: line text} if similarity > threshold.
    """
    results = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        field, score = most_similar_field(line, field_labels)
        if score >= threshold:
            results[field] = line
    return results


# ✅ Wrapper for compatibility with extraction_agent.py
from typing import Optional

def run_sbert_extraction(text: str, field_labels: Optional[List[str]] = None, threshold: float = 0.6) -> Dict[str, str]:
    """
    Wrapper around SBERT similarity-based extraction.
    This keeps compatibility with extraction_agent.py which calls run_sbert_extraction().
    """
    if field_labels is None:
        # Default field labels (can be dynamically fetched from FieldAgent if needed)
        field_labels = [
            "CarrierName", "CarrierSCAC", "VehicleNumber", "SealNumber",
            "ProductDetails", "FreightTerm", "ModeOfTransport",
            "UNNumber", "HazardClass", "Terminal", "DocumentRefNumber",
            "InvoiceNumber", "BatchNumber", "ShippersBOLNo"
        ]
    return extract_with_sbert(text, field_labels, threshold)
