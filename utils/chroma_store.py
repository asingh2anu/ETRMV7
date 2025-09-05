# utils/chroma_store.py
from __future__ import annotations
from typing import List, Dict, Any, Optional
import uuid
import chromadb
from chromadb import PersistentClient
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

# Single persistent client (survives restarts)
_client: Optional[PersistentClient] = None
_embedder = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")

COLLECTIONS = {
    "field_rules": "field_rules",          # field name, aliases, constraints
    "extracted_data": "extracted_data",    # raw extracted values per doc/field
    "feedback_schema": "feedback_schema",  # structured feedback rules (key/values)
    "feedback_kb": "feedback_kb",          # vector KB of corrections
}

def get_client() -> PersistentClient:
    global _client
    if _client is None:
        _client = PersistentClient(path="./chroma_store")
    return _client

def get_collection(name: str):
    c = get_client()
    return c.get_or_create_collection(
        name=name,
        embedding_function=_embedder,
        metadata={"hnsw:space": "cosine"}
    )

# ---------- Field Rules ----------
def upsert_field_rule(field: str, aliases: List[str], meta: Optional[Dict[str, Any]] = None):
    """
    Store/refresh field rules (field name + aliases). One doc per alias for better recall.
    """
    col = get_collection(COLLECTIONS["field_rules"])
    ids, docs, metadatas = [], [], []
    meta = meta or {}
    for i, alias in enumerate(sorted(set([field] + aliases))):
        ids.append(f"{field}::{i}")
        docs.append(alias)
        m = {"field": field, "alias": alias}
        m.update(meta)
        metadatas.append(m)
    # Chroma upsert: add with same ids overwrites
    col.upsert(ids=ids, documents=docs, metadatas=metadatas)

def search_field(field_or_text: str, k: int = 5):
    col = get_collection(COLLECTIONS["field_rules"])
    return col.query(query_texts=[field_or_text], n_results=k)

# ---------- Extracted Data ----------
def log_extraction(doc_id: str, field: str, value: str, source: str, score: float, meta: Optional[Dict[str, Any]] = None):
    col = get_collection(COLLECTIONS["extracted_data"])
    _id = f"{doc_id}::{field}::{uuid.uuid4().hex[:8]}"
    metadata = {"doc_id": doc_id, "field": field, "source": source, "score": score}
    if meta: metadata.update(meta)
    col.add(ids=[_id], documents=[value], metadatas=[metadata])

def search_extracted(doc_id: Optional[str], field: Optional[str], text: str, k: int = 5):
    col = get_collection(COLLECTIONS["extracted_data"])
    where = {}
    if doc_id: where["doc_id"] = {"$eq": doc_id}
    if field: where["field"] = {"$eq": field}
    return col.query(query_texts=[text], n_results=k, where=where or None)

# ---------- Feedback (Schema + KB) ----------
def upsert_feedback_schema(rule_key: str, content: str, meta: Optional[Dict[str, Any]] = None):
    col = get_collection(COLLECTIONS["feedback_schema"])
    _id = f"{rule_key}"
    m = {"rule_key": rule_key}
    if meta: m.update(meta)
    col.upsert(ids=[_id], documents=[content], metadatas=[m])

def add_feedback_kb(field: str, wrong_value: str, correct_value: str, meta: Optional[Dict[str, Any]] = None):
    """
    Save a correction example (used by AutoCorrectionAgent).
    """
    col = get_collection(COLLECTIONS["feedback_kb"])
    _id = f"{field}::{uuid.uuid4().hex[:8]}"
    doc = f"{field} -> {wrong_value} => {correct_value}"
    m = {"field": field, "wrong": wrong_value, "correct": correct_value}
    if meta: m.update(meta)
    col.add(ids=[_id], documents=[doc], metadatas=[m])

def suggest_correction(field: str, candidate_value: str, k: int = 5):
    """
    Retrieve nearest feedback examples for (field, candidate_value).
    """
    col = get_collection(COLLECTIONS["feedback_kb"])
    q = f"{field} -> {candidate_value}"
    return col.query(query_texts=[q], n_results=k, where={"field": {"$eq": field}})
