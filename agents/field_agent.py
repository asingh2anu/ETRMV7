from __future__ import annotations
import os
import re
import json
from typing import Dict, List, Any, Optional
import spacy
import warnings

def load_spacy_model():
    try:
        return spacy.load("en_core_web_md")
    except OSError:
        warnings.warn(
            "⚠️ en_core_web_md not found. Falling back to en_core_web_sm (no vectors). "
            "Install with: python -m spacy download en_core_web_md",
            UserWarning
        )
        return spacy.load("en_core_web_sm")

nlp = load_spacy_model()


class FieldAgent:
    _last_custom_fields: List[str] = []

    def __init__(self,
                 excel_path: Optional[str] = None,
                 persist_dir: Optional[str] = None,
                 pdf_dir: Optional[str] = None,
                 transport_only: bool = True):
        self.current_template: Optional[str] = None
        self.persist_dir = persist_dir
        self.transport_only: bool = transport_only  

        # Only catalogs of keys – no values
        self.FIELD_CATALOG: Dict[str, Dict[str, List[str]]] = {
            "BOL": {
                "Top 10": [
                    "ShippersBOLNo", "LoadDate", "Origin", "Destination",
                    "ProductDetails", "UNNumber", "HazardClass",
                    "ConsigneeNameAddress", "ShipperNameAddress", "PurchaseOrderNumber"
                ],
                "Top 30": [
                    "CarrierName", "CarrierSCAC", "SealNumber", "ContainerNumber",
                    "NetGallons", "GrossGallons", "BillTo", "Notes",
                    "DriverName", "DriverLicense", "VehicleNumber", "BatchNumber",
                    "Terminal", "ModeOfTransport", "InvoiceNumber", "ShippingDate",
                    "ArrivalDate", "BillOfLadingDate", "UNHazmatCode", "FreightTerm",
                    "Temperature", "Gravity", "DocumentRefNumber", "State",
                    "DestinationState", "OriginState", "TaxInfo", "Country",
                    "CommodityCode", "HazmatInformation"
                ],
            },
            "Non-BOL": {
                "Top 10": [
                    "DocumentRefNumber", "InvoiceNumber", "Shipper", "Consignee", "ProductDetails",
                    "Quantity", "GrossWeight", "NetWeight", "Origin", "Destination"
                ],
                "Top 30": [
                    "BatchNumber", "FreightTerm", "ModeOfTransport", "DriverName", "VehicleNumber",
                    "SealNumber", "UNNumber", "HazardClass", "Terminal", "DeliveryNote",
                    "LoadDate", "LoadingTime", "UnloadingTime", "CarrierName", "CarrierSCAC",
                    "Temperature", "LoadID", "Dispatcher", "ShippersBOLNo", "Remarks"
                ],
            },
        }

    # ---------------- Public API ----------------
    def set_template(self, template: str) -> None:
        """Set template type (BOL / Non-BOL)."""
        self.current_template = template

    def get_fields(self, mode: str) -> List[str]:
        """Return fields based on mode (Top 10, Top 30, All)."""
        if not self.current_template:
            return []
        if mode and mode.strip().lower() == "all":
            return self.get_all_fields()
        return self.FIELD_CATALOG.get(self.current_template, {}).get(mode, [])

    def select_fields(self,
                      field_mode: str,
                      custom_fields: Optional[List[str]] = None) -> List[str]:
        """Select which fields to output based on mode."""
        mode = (field_mode or "").strip().lower()
        if mode == "top 10":
            return self.get_fields("Top 10")
        if mode == "top 30":
            return self.get_fields("Top 30")
        if mode == "all":
            return self.get_all_fields()
        if mode == "custom":
            fields = (custom_fields or self._last_custom_fields or [])
            seen, out = set(), []
            for f in fields:
                k = (f or "").strip().lower()
                if k and k not in seen:
                    seen.add(k)
                    out.append(f)
            self._last_custom_fields = out[:]
            return out
        return self.get_fields("Top 10")

    def get_all_fields(self) -> List[str]:
        """Return all canonical fields for the current template."""
        if not self.current_template:
            return []
        cat = self.FIELD_CATALOG.get(self.current_template, {})
        base = list({*cat.get("Top 10", []), *cat.get("Top 30", [])})
        return sorted(base)

    def process_fields(self,
                       mode: str,
                       custom_fields: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Public API – return only field keys (no values).
        """
        fields = self.select_fields(mode, custom_fields)
        payload: Dict[str, Any] = {
            "template": self.current_template,
            "field_list": {"fields": fields}
        }
        return payload



# from __future__ import annotations

# import os
# import re
# import json
# from typing import Dict, List, Tuple, Any, Optional
# import spacy
# import warnings

# def load_spacy_model():
#     try:
#         return spacy.load("en_core_web_md")
#     except OSError:
#         warnings.warn(
#             "⚠️ en_core_web_md not found. Falling back to en_core_web_sm (no vectors). "
#             "Install with: python -m spacy download en_core_web_md",
#             UserWarning
#         )
#         return spacy.load("en_core_web_sm")

# nlp = load_spacy_model()

# # ---------- Optional deps ----------
# try:
#     import fitz  # PyMuPDF
# except Exception:
#     fitz = None

# try:
#     import chromadb
# except Exception:
#     chromadb = None

# try:
#     import pandas as pd
# except Exception:
#     pd = None

# try:
#     from nltk.corpus import wordnet as wn
# except Exception:
#     wn = None

# # Load a spaCy model (better: use md or lg instead of sm)
# try:
#     _NLP = spacy.load("en_core_web_md")
# except OSError:
#     _NLP = spacy.load("en_core_web_sm")  # fallback if md not installe
# except Exception:
#     _NLP = None

# try:
#     from sentence_transformers import SentenceTransformer, util as sbert_util
#     _SBERT_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
# except Exception:
#     _SBERT_MODEL = None
#     sbert_util = None


# # ---------- Helpers ----------
# _WS = re.compile(r"\s+")

# def _norm(s: str) -> str:
#     return _WS.sub(" ", (s or "").strip())

# def _normalize_label(span: str) -> str:
#     s = re.sub(r"^[^\w#]+|[^\w%]+$", "", span or "")
#     s = _WS.sub(" ", s)
#     return s.strip()

# def _read_pdf_text(pdf_path: str) -> str:
#     if fitz is None:
#         return ""
#     try:
#         doc = fitz.open(pdf_path)
#         texts = [page.get_text("text") for page in doc]  # type: ignore
#         return "\n".join(texts)
#     except Exception:
#         return ""


# # ---------- Domain cues ----------
# FIELD_CUES: Dict[str, re.Pattern] = {
#     "ShippersBOLNo": re.compile(r"\b(BOL|Bill of Lading|B\/L)\b[:#\s]*", re.IGNORECASE),
#     "CarrierName": re.compile(r"\b(Carrier|Hauler|Transporter|Logistics Provider)\b[:#\s]*", re.IGNORECASE),
#     "CarrierSCAC": re.compile(r"\b(SCAC|SCAC Code|Carrier Code)\b[:#\s]*", re.IGNORECASE),
#     "VehicleNumber": re.compile(r"\b(Vehicle|Truck|Tractor|Trailer|Unit)\s*(No|#)?\b[:#\s]*", re.IGNORECASE),
#     "SealNumber": re.compile(r"\b(Seal)\s*(No|#|ID)?\b[:#\s]*", re.IGNORECASE),
#     "ProductDetails": re.compile(r"\b(Product|Commodity|Material)\b[:#\s]*", re.IGNORECASE),
#     "FreightTerm": re.compile(r"\b(Freight\s*Terms?|FOB|Prepaid|Collect)\b[:#\s]*", re.IGNORECASE),
#     "ModeOfTransport": re.compile(r"\b(Mode\s*of\s*Transport|Transport\s*Mode|Truck|Rail|Vessel|Pipeline)\b[:#\s]*", re.IGNORECASE),
#     "UNNumber": re.compile(r"\b(UN\s*(No|Number|ID|Code)?)\b[:#\s]*", re.IGNORECASE),
#     "HazardClass": re.compile(r"\b(Haz(ard)?(ous)?(mat)?\s*Class)\b[:#\s]*", re.IGNORECASE),
#     "Terminal": re.compile(r"\b(Terminal|Loading\s*Rack|Rack)\b[:#\s]*", re.IGNORECASE),
#     "DocumentRefNumber": re.compile(r"\b(Document|Doc)\s*(Ref(erence)?|#|No|Number)\b[:#\s]*", re.IGNORECASE),
#     "InvoiceNumber": re.compile(r"\b(Invoice)\s*(No|#|Number)?\b[:#\s]*", re.IGNORECASE),
#     "BatchNumber": re.compile(r"\b(Batch|Lot)\s*(No|#|Number)?\b[:#\s]*", re.IGNORECASE),
# }

# # ---------- Transport lexicon ----------
# TRANSPORT_LEXICON: Dict[str, List[str]] = {
#     "CarrierName": ["Hauler", "Motor Carrier", "Logistics Provider", "Transporter"],
#     "CarrierSCAC": ["SCAC", "SCAC Code", "Carrier Code"],
#     "VehicleNumber": ["Truck No", "Tractor No", "Trailer No", "Unit No"],
#     "SealNumber": ["Seal No", "Seal #", "Seal ID"],
#     "ShippersBOLNo": ["BOL", "B/L No", "Bill of Lading", "BOL No", "BOL #"],
#     "ProductDetails": ["Commodity", "Material", "Product Name", "Line Item"],
#     "FreightTerm": ["Prepaid", "Collect", "FOB", "Freight Terms"],
#     "ModeOfTransport": ["Mode", "Transport Mode", "Truck", "Rail", "Pipeline", "Vessel"],
#     "UNNumber": ["UN No", "UN Code", "UN ID"],
#     "HazardClass": ["Haz Class", "Hazmat Class"],
#     "Terminal": ["Terminal Name", "Loading Rack", "Rack"],
#     "DocumentRefNumber": ["Reference No", "Ref #", "Doc Ref"],
#     "InvoiceNumber": ["Invoice No", "Inv #"],
#     "BatchNumber": ["Batch No", "Lot No"],
# }


# class FieldAgent:
#     _last_custom_fields: List[str] = []

#     def __init__(self,
#                  excel_path: Optional[str] = None,
#                  json_syn_path: Optional[str] = None,
#                  persist_dir: Optional[str] = None,
#                  pdf_dir: Optional[str] = None,
#                  proposed_config_path: Optional[str] = None,
#                  transport_only: bool = True):
#         self.current_template: Optional[str] = None
#         self.persist_dir = persist_dir
#         self.use_llm_synonyms: bool = False
#         self.transport_only: bool = transport_only  

#         self.synonym_map: Dict[str, List[str]] = {}
#         self.harvested_synonyms: Dict[str, List[str]] = {}
#         self.excel_fields: Dict[str, List[Dict[str, Any]]] = {}
#         self.synonyms_from_config: Dict[str, List[str]] = {}
#         self.fallback_synonyms: Dict[str, List[str]] = {}

#         # Catalog scaffold
#         self.FIELD_CATALOG: Dict[str, Dict[str, List[str]]] = {
#             "BOL": {
#                 "Top 10": [
#                     "ShippersBOLNo", "LoadDate", "Origin", "Destination",
#                     "ProductDetails", "UNNumber", "HazardClass",
#                     "ConsigneeNameAddress", "ShipperNameAddress", "PurchaseOrderNumber"
#                 ],
#                 "Top 30": [
#                     "CarrierName", "CarrierSCAC", "SealNumber", "ContainerNumber",
#                     "NetGallons", "GrossGallons", "BillTo", "Notes",
#                     "DriverName", "DriverLicense", "VehicleNumber", "BatchNumber",
#                     "Terminal", "ModeOfTransport", "InvoiceNumber", "ShippingDate",
#                     "ArrivalDate", "BillOfLadingDate", "UNHazmatCode", "FreightTerm",
#                     "Temperature", "Gravity", "DocumentRefNumber", "State",
#                     "DestinationState", "OriginState", "TaxInfo", "Country",
#                     "CommodityCode", "HazmatInformation"
#                 ],
#             },
#             "Non-BOL": {
#                 "Top 10": [
#                     "DocumentRefNumber", "InvoiceNumber", "Shipper", "Consignee", "ProductDetails",
#                     "Quantity", "GrossWeight", "NetWeight", "Origin", "Destination"
#                 ],
#                 "Top 30": [
#                     "BatchNumber", "FreightTerm", "ModeOfTransport", "DriverName", "VehicleNumber",
#                     "SealNumber", "UNNumber", "HazardClass", "Terminal", "DeliveryNote",
#                     "LoadDate", "LoadingTime", "UnloadingTime", "CarrierName", "CarrierSCAC",
#                     "Temperature", "LoadID", "Dispatcher", "ShippersBOLNo", "Remarks"
#                 ],
#             },
#         }

#     # ---------------- Public API ----------------
#     def set_template(self, template: str) -> None:
#         self.current_template = template

#     def set_transport_only(self, enable: bool = True) -> None:
#         self.transport_only = bool(enable)

#     def get_fields(self, mode: str) -> List[str]:
#         if not self.current_template:
#             return []
#         if mode and mode.strip().lower() == "all":
#             return self.get_all_fields()
#         return self.FIELD_CATALOG.get(self.current_template, {}).get(mode, [])

#     def select_fields(self, field_mode: str,
#                       custom_fields: Optional[List[str]] = None,
#                       pdf_path: Optional[str] = None) -> List[str]:
#         mode = (field_mode or "").strip().lower()
#         if mode == "top 10":
#             return self.get_fields("Top 10")
#         if mode == "top 30":
#             return self.get_fields("Top 30")
#         if mode == "all":
#             return self.get_all_fields(pdf_path=pdf_path)
#         if mode == "custom":
#             fields = (custom_fields or self._last_custom_fields or [])
#             seen, out = set(), []
#             for f in fields:
#                 k = (f or "").strip().lower()
#                 if k and k not in seen:
#                     seen.add(k)
#                     out.append(f)
#             self._last_custom_fields = out[:]
#             return out
#         return self.get_fields("Top 10")

#     def get_all_fields(self, pdf_path: Optional[str] = None) -> List[str]:
#         if not self.current_template:
#             return []
#         cat = self.FIELD_CATALOG.get(self.current_template, {})
#         base = list({*cat.get("Top 10", []), *cat.get("Top 30", [])})

#         # DB (Chroma) rules
#         try:
#             chroma_rules = self.get_field_rules_from_chroma(self.current_template)
#             chroma_fields = [r.get("field") for r in chroma_rules if r.get("field")]
#         except Exception:
#             chroma_fields = []

#         # Excel-backed schema
#         excel_fields: List[str] = []
#         if self.excel_fields:
#             for tpl, rows in self.excel_fields.items():
#                 if (tpl or "general") == (self.current_template or "general"):
#                     for r in rows:
#                         if r.get("field_name"):
#                             excel_fields.append(str(r["field_name"]))

#         # Harvested
#         harvested_fields = list(self.harvested_synonyms.keys())

#         # Discover from PDF
#         discovered_fields: List[str] = []
#         if pdf_path and os.path.isfile(pdf_path):
#             text = _read_pdf_text(pdf_path)
#             for line in text.splitlines():
#                 if ":" in line:
#                     key = line.split(":", 1)[0].strip()
#                     if 2 <= len(key) <= 40:
#                         discovered_fields.append(key)

#         # Merge + dedup
#         seen, out = set(), []
#         for name in base + chroma_fields + excel_fields + harvested_fields + discovered_fields:
#             if not name:
#                 continue
#             k = name.lower().strip()
#             if k in seen:
#                 continue
#             seen.add(k)
#             out.append(name)
#         return out

#     def process_fields(self, mode: str,
#                        custom_fields: Optional[List[str]] = None,
#                        pdf_path: Optional[str] = None) -> Dict[str, Any]:
#         fields = self.select_fields(mode, custom_fields, pdf_path=pdf_path)
#         synonyms_pack: Dict[str, Dict[str, Any]] = {}

#         for f in fields:
#             syn_pack = self.get_synonyms_with_scores(f, use_llm=self.use_llm_synonyms)
#             synonyms_pack[f] = syn_pack

#         # Build domain-only filtered synonyms
#         DOMAIN_KEYS = ("manual", "transport_lexicon", "harvested")
#         filtered_map: Dict[str, Dict[str, Any]] = {}
#         for field, data in synonyms_pack.items():
#             sources = data.get("sources", {}) if isinstance(data.get("sources"), dict) else {}
#             keep: List[str] = []
#             for k in DOMAIN_KEYS:
#                 vals = sources.get(k, [])
#                 if isinstance(vals, list):
#                     keep.extend(vals)

#             dedup: List[str] = []
#             seen = set()
#             for s in keep:
#                 if not isinstance(s, str):
#                     continue
#                 t = s.strip()
#                 if not t:
#                     continue
#                 key = t.lower()
#                 if key in seen:
#                     continue
#                 seen.add(key)
#                 if len(t) <= 40:
#                     dedup.append(t)
#             if field.lower() not in seen:
#                 dedup = [field] + dedup
#             filtered_map[field] = {"final": dedup}

#         payload: Dict[str, Any] = {
#             "template": self.current_template,
#             "selected_fields": fields,
#             "synonyms": synonyms_pack,
#             "field_list": {"fields": fields},
#             "field_synonyms": synonyms_pack,
#             "normalized": {
#                 "fields": fields,
#                 "synonyms": synonyms_pack,
#                 "synonyms_filtered": filtered_map
#             }
#         }
#         return payload

#     # ---------------- Synonyms pipeline ----------------
#     def get_synonyms_with_scores(self, field_name: str, use_llm: bool = False) -> Dict[str, Any]:
#         sources: Dict[str, List[str]] = {}
#         transport_only = bool(getattr(self, "transport_only", True))

#         manual = self.get_manual_synonyms(field_name)
#         sources["manual"] = manual

#         harvested = list(self.harvested_synonyms.get(field_name, []) or [])
#         sources["harvested"] = harvested

#         transport_lex = list(TRANSPORT_LEXICON.get(field_name, []) or [])
#         sources["transport_lexicon"] = transport_lex

#         allowlist = list(dict.fromkeys(manual + transport_lex + harvested))
#         allowset_lower = {s.lower() for s in allowlist}

#         wn_syns: List[str] = []
#         if not transport_only and wn is not None:
#             try:
#                 for ss in wn.synsets(field_name.replace(" ", "_")):
#                     if ss is not None and hasattr(ss, "lemma_names"):
#                         for l in ss.lemma_names():
#                             wn_syns.append(_norm(l.replace("_", " ")))
#             except Exception:
#                 pass
#         sources["wordnet"] = sorted(list(dict.fromkeys(wn_syns)))

#         spacy_syns: List[str] = []
#         if _NLP is not None and allowlist:
#             try:
#                 doc = _NLP(field_name)
#                 head = doc[-1].text if doc else field_name
#                 sims = []
#                 htok = _NLP(head)[0] if _NLP and _NLP(head) else None
#                 for c in allowlist:
#                     cd = _NLP(c)
#                     if htok is not None and cd.vector_norm:
#                         sims.append((c, htok.similarity(cd[0]) if len(cd) else 0.0))
#                 sims.sort(key=lambda x: x[1], reverse=True)
#                 spacy_syns = [c for c, _ in sims[:10]]
#             except Exception:
#                 pass
#         sources["spacy"] = spacy_syns

#         sbert_syns: List[str] = []
#         if _SBERT_MODEL is not None and sbert_util is not None:
#             try:
#                 bag = allowlist if transport_only else list(dict.fromkeys(allowlist + sources["wordnet"]))
#                 if bag:
#                     q_emb = _SBERT_MODEL.encode([field_name], convert_to_tensor=True, normalize_embeddings=True)
#                     c_emb = _SBERT_MODEL.encode(bag, convert_to_tensor=True, normalize_embeddings=True)
#                     scores = sbert_util.cos_sim(q_emb, c_emb)[0].cpu().tolist()
#                     ranked = sorted(zip(bag, scores), key=lambda x: x[1], reverse=True)[:15]
#                     sbert_syns = [w for w, _ in ranked]
#             except Exception:
#                 pass
#         sources["sbert"] = sbert_syns

#         llm_syns: List[str] = []
#         if use_llm:
#             try:
#                 llm_syns = self._llm_transport_synonyms(field_name)
#             except Exception:
#                 llm_syns = []
#         sources["llm"] = llm_syns

#         final_groups_transport = ["manual", "transport_lexicon", "harvested", "spacy", "sbert", "llm"]
#         final_groups_general   = ["manual", "transport_lexicon", "wordnet", "harvested", "spacy", "sbert", "llm"]
#         groups = final_groups_transport if transport_only else final_groups_general

#         final: List[str] = []
#         seen_lower = set()
#         for group in groups:
#             for term in sources.get(group, []) or []:
#                 t = _norm(term)
#                 if not t:
#                     continue
#                 if transport_only and t.lower() not in allowset_lower:
#                     continue
#                 k = t.lower()
#                 if k not in seen_lower:
#                     seen_lower.add(k)
#                     final.append(t)

#         if field_name.lower() not in seen_lower:
#             final = [field_name] + final

#         return {"final": final, "sources": sources}

#     def get_manual_synonyms(self, field_name: str) -> List[str]:
#         if field_name in self.synonyms_from_config:
#             base = list(self.synonyms_from_config[field_name])
#         elif field_name in self.synonym_map:
#             base = list(self.synonym_map[field_name])
#         else:
#             base = list(self.fallback_synonyms.get(field_name, []))
#         base = list(dict.fromkeys(base + TRANSPORT_LEXICON.get(field_name, []) + [field_name]))
#         return base

#     def get_field_rules_from_chroma(self, template: str) -> List[Dict[str, Any]]:
#         if chromadb is None or not self.persist_dir:
#             return []
#         try:
#             client = chromadb.PersistentClient(path=self.persist_dir)
#             col = client.get_or_create_collection(name="field_rules")
#             res = col.get(include=["metadatas", "documents"])
#             out = []
#             for meta in (res.get("metadatas") or []):
#                 if not isinstance(meta, dict):
#                     continue
#                 if str(meta.get("template", "")).lower() == str(template or "").lower():
#                     out.append({
#                         "field": meta.get("field") or meta.get("name"),
#                         "meta": meta
#                     })
#             return out
#         except Exception:
#             return []

#     def _llm_transport_synonyms(self, field_name: str) -> List[str]:
#         seed = {
#             "CarrierName": ["Carrier", "Hauler Name", "Transport Company"],
#             "ProductDetails": ["Product", "Commodity Name", "Material Desc"],
#             "VehicleNumber": ["Vehicle ID", "Truck ID", "Unit ID"],
#             "ShippersBOLNo": ["B/L Number", "BOL Identifier"],
#             "SealNumber": ["Seal Identifier", "Seal Code"],
#         }
#         return seed.get(field_name, [])
