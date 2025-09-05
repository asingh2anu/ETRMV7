import os
from typing import List, Dict, Any, Optional, Mapping
import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
import json
import uuid

# ---------------- Singleton Client ----------------
_client_instance: Any = None  # Pylance-safe type


def get_client(persist_dir: Optional[str] = None) -> Any:
    """
    Return a singleton Chroma client. Ensures only one client per process.
    """
    global _client_instance
    if _client_instance is None:
        persist_dir = persist_dir or os.getenv("CHROMA_PATH", "./.chroma")
        os.makedirs(persist_dir, exist_ok=True)
        settings = Settings(
            persist_directory=persist_dir,
            anonymized_telemetry=False,
        )
        _client_instance = chromadb.Client(settings=settings)
    return _client_instance


def sanitize_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    Ensure all metadata values are ChromaDB-compatible.
    Dicts/lists -> JSON strings, others -> str/int/float/bool/None.
    """
    clean_meta = {}
    for k, v in metadata.items():
        if isinstance(v, (dict, list)):
            clean_meta[k] = json.dumps(v)  # safely stringify
        elif isinstance(v, (str, int, float, bool)) or v is None:
            clean_meta[k] = v
        else:
            clean_meta[k] = str(v)  # fallback to string
    return clean_meta


def deserialize_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert JSON strings back into dicts/lists if possible.
    """
    clean_meta = {}
    for k, v in (metadata or {}).items():
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                clean_meta[k] = parsed
            except (json.JSONDecodeError, TypeError):
                clean_meta[k] = v
        else:
            clean_meta[k] = v
    return clean_meta


def get_embedder(model_name: str = "all-MiniLM-L6-v2"):
    return embedding_functions.SentenceTransformerEmbeddingFunction(model_name=model_name)


def get_collection(client: Any, name: str, embedder=None):
    """
    Get or create a Chroma collection with optional embedder.
    """
    embedder = embedder or get_embedder()
    try:
        col = client.get_collection(name=name)
    except Exception:
        col = client.create_collection(
            name=name, embedding_function=embedder, metadata={"hnsw:space": "cosine"}
        )
    return col


# ---------------- Chroma Store Wrapper ----------------
class ChromaStore:
    def __init__(self, persist_dir: Optional[str] = None):
        self.client = get_client(persist_dir)
        self.embedder = get_embedder()
        self.templates = get_collection(self.client, "templates", self.embedder)
        self.fields = get_collection(self.client, "fields", self.embedder)
        self.feedback_kb = get_collection(self.client, "feedback_kb", self.embedder)
        self.extractions = get_collection(self.client, "extractions", self.embedder)
        self.validations = get_collection(self.client, "validations", self.embedder)

    # -------- Field Rules --------
    def upsert_field_rule(
        self, template: str, field_name: str, aliases: List[str], rules: Dict[str, Any]
    ):
        doc_id = f"{template}::{field_name}".lower()
        text = " ".join([field_name] + aliases + [rules.get("description", "")])
        metadata = {
            "template": template,
            "field": field_name,
            "aliases": aliases,
            "rules": rules,
        }
        self.fields.upsert(
            ids=[doc_id],
            documents=[text],
            metadatas=[sanitize_metadata(metadata)],
        )

    def get_field_rules_by_template(self, template: str) -> List[Dict[str, Any]]:
        results = self.fields.get(where={"template": template})
        if not results or not results.get("ids"):
            return []
        out = []
        for mid, meta in zip(results["ids"], results.get("metadatas") or []):
            item = {"id": mid, **deserialize_metadata(meta or {})}
            out.append(item)
        return out

    def search_fields(
        self, query: str, template: Optional[str] = None, n: int = 5
    ) -> List[Dict[str, Any]]:
        where: Optional[Mapping[str, Any]] = {"template": template} if template else None
        res = self.fields.query(query_texts=[query], n_results=n, where=where)
        if not res or not res.get("ids") or not res["ids"][0]:
            return []
        hits = []
        for i in range(len(res["ids"][0])):
            hits.append(
                {
                    "id": res["ids"][0][i],
                    "distance": (res.get("distances") or [[None]])[0][i],
                    "metadata": deserialize_metadata(
                        (res.get("metadatas") or [[{}]])[0][i]
                    ),
                    "document": (res.get("documents") or [[None]])[0][i],
                }
            )
        return hits

    # -------- Feedback KB --------
    def add_feedback(
        self,
        template: str,
        field_name: str,
        pdf_id: str,
        incorrect_value: str,
        correct_value: str,
        note: str = "",
    ):
        doc_id = f"fb::{template}::{field_name}::{pdf_id}".lower()
        text = f"{field_name} incorrect: {incorrect_value} -> correct: {correct_value}. {note}"
        meta = {
            "template": template,
            "field": field_name,
            "pdf_id": pdf_id,
            "incorrect_value": incorrect_value,
            "correct_value": correct_value,
            "note": note,
        }
        self.feedback_kb.upsert(
            ids=[doc_id],
            documents=[text],
            metadatas=[sanitize_metadata(meta)],
        )

    def search_feedback(
        self, template: str, field_name: str, query: str, n: int = 5
    ) -> List[Dict[str, Any]]:
        where: Mapping[str, Any] = {"template": template, "field": field_name}
        res = self.feedback_kb.query(query_texts=[query], n_results=n, where=where)
        if not res or not res.get("ids") or not res["ids"][0]:
            return []
        hits = []
        for i in range(len(res["ids"][0])):
            hits.append(
                {
                    "id": res["ids"][0][i],
                    "metadata": deserialize_metadata(
                        (res.get("metadatas") or [[{}]])[0][i]
                    ),
                    "document": (res.get("documents") or [[None]])[0][i],
                }
            )
        return hits

    # -------- Extractions History --------
    def add_extraction_result(
        self, pdf_id: str, template: str, extracted_fields: Dict[str, Any]
    ):
        doc_id = f"ex::{template}::{pdf_id}".lower()
        text_parts = [f"{k}: {v}" for k, v in extracted_fields.items()]
        text = f"PDF {pdf_id} ({template}) " + " | ".join(text_parts)
        meta = {
            "pdf_id": pdf_id,
            "template": template,
            "fields": extracted_fields,
        }
        self.extractions.upsert(
            ids=[doc_id],
            documents=[text],
            metadatas=[sanitize_metadata(meta)],
        )

    def get_extractions(self, pdf_id: Optional[str] = None) -> List[Dict[str, Any]]:
        where = {"pdf_id": pdf_id} if pdf_id else {}
        results = self.extractions.get(where=where)
        return [deserialize_metadata(m) for m in (results.get("metadatas") or [])]

    # -------- Validation History --------
    def add_validation_result(
        self,
        pdf_id: str,
        template: str,
        validation_json: Dict[str, Any],
        validation_key_values: Dict[str, Any],
    ):
        doc_id = f"val::{template}::{pdf_id}".lower()
        text = f"Validation results for {pdf_id} ({template})"
        meta = {
            "pdf_id": pdf_id,
            "template": template,
            "validation_json": validation_json,
            "validation_key_values": validation_key_values,
        }
        self.validations.upsert(
            ids=[doc_id],
            documents=[text],
            metadatas=[sanitize_metadata(meta)],
        )

    def get_validations(self, pdf_id: Optional[str] = None) -> List[Dict[str, Any]]:
        where = {"pdf_id": pdf_id} if pdf_id else {}
        results = self.validations.get(where=where)
        return [deserialize_metadata(m) for m in (results.get("metadatas") or [])]

    def add_document(self, collection_name, document, metadata):
        col = self.client.get_or_create_collection(collection_name)
        col.add(
            documents=[document],
            metadatas=[metadata],
            ids=[f"{collection_name}_{uuid.uuid4().hex}"]
        )