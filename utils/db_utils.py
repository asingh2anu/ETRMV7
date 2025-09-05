# utilsdb.py
import os
import uuid
import json
import chromadb
from chromadb.config import Settings
from datetime import datetime
from typing import Optional


class ChromaStore:
    def __init__(self, path: str = "./chroma_db"):
        self.client = chromadb.PersistentClient(
            path=path,
            settings=Settings(anonymized_telemetry=False)
        )

    def get_or_create_collection(self, name: str):
        """Get or create a Chroma collection"""
        return self.client.get_or_create_collection(name=name)
    def add_document(self, collection_name: str, document: str, metadata: Optional[dict] = None):
        """Add a single document with metadata"""
        col = self.get_or_create_collection(collection_name)
        doc_id = f"{collection_name}_{uuid.uuid4().hex}"
        col.add(
            ids=[doc_id],
            documents=[document],
            metadatas=[metadata or {"timestamp": datetime.utcnow().isoformat()}]
        )
        return doc_id
        return doc_id

    def add_json(self, collection_name: str, data: dict, metadata: Optional[dict] = None):
        """Helper to store JSON serializable data"""
        return self.add_document(
            collection_name=collection_name,
            document=json.dumps(data, default=str),
            metadata=metadata
        )
